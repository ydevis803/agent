"""CLI del agente.

  gmail-subs scan   [--days 90] [--ai] [--out output]     → informe + plan.json (sin tocar nada)
  gmail-subs apply  [--plan output/plan.json] [--dry-run] → ejecuta el plan aprobado
  gmail-subs run    [--days 90] [--ai] [--yes]            → scan + confirmación + apply
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from .analyzer import analyze
from .executor import execute
from .gmail_client import GmailClient
from .models import Action
from .planner import build_plan, load_plan, save_plan
from .report import write_reports

_SHORT = {
    Action.UNSUBSCRIBE_AND_BLOCK: "BAJA+BLOQUEO",
    Action.UNSUBSCRIBE: "BAJA",
    Action.ARCHIVE: "ARCHIVAR",
    Action.REVIEW: "REVISAR",
    Action.KEEP: "CONSERVAR",
}


def _protected(args) -> set[str]:
    items = set()
    for raw in (args.protect or []):
        items.update(p.strip().lower() for p in raw.split(",") if p.strip())
    env = os.environ.get("GMAIL_SUBS_PROTECT", "")
    items.update(p.strip().lower() for p in env.split(",") if p.strip())
    return items


def _progress(done: int, total: int) -> None:
    print(f"\r  descargando metadatos {done}/{total}", end="", flush=True)
    if done >= total:
        print()


def cmd_scan(args) -> int:
    out = Path(args.out)
    client = GmailClient(write=False, credentials_file=args.credentials, token_dir=args.token_dir)
    account = client.profile_email()
    print(f"Cuenta: {account}. Buscando suscripciones de los últimos {args.days} días…")
    messages = client.scan(days=args.days, max_results=args.max, progress=_progress)
    recs = analyze(messages, _protected(args))
    print(f"{len(messages)} correos revisados, {len(recs)} remitentes de suscripción.")

    ai_summary = None
    if args.ai:
        from .ai import review_with_claude
        print("Pidiendo a Claude que revise las recomendaciones…")
        ai_summary = review_with_claude(recs)

    md, js = write_reports(recs, out, args.days, account, ai_summary)
    plan = build_plan(recs, include_review=args.include_review)
    plan_path = out / "plan.json"
    save_plan(plan, plan_path)

    print()
    for rec in recs:
        s = rec.stats
        print(f"  [{_SHORT[rec.action]:<12}] {s.sender_name[:32]:<32} {s.sender_email:<40} "
              f"{s.total:>3} correos  abre {round(s.open_rate * 100):>3}%  "
              f"borra sin abrir {s.trashed_unread:>2}  spam {s.spam}")
    if ai_summary:
        print(f"\nResumen de Claude:\n{ai_summary}")
    print(f"\nInforme: {md}\nDatos: {js}\nPlan ({len(plan)} acciones, pendiente de aprobación): {plan_path}")
    print("Revisa el plan y ejecuta `gmail-subs apply` (o `run --yes`) para aplicarlo.")
    return 0


def _confirm_plan(plan, assume_yes: bool) -> None:
    if not plan:
        print("No hay acciones pendientes.")
        return
    print("\nAcciones propuestas:")
    for i, item in enumerate(plan, 1):
        print(f"\n{i}. [{_SHORT[item.action]}] {item.sender_name} <{item.sender_email}>")
        print(f"   {item.reason}")
        for step in item.steps:
            print(f"   - {step}")
    if assume_yes:
        for item in plan:
            item.approved = True
        return
    if not sys.stdin.isatty():
        print("\nSin terminal interactivo: usa --yes para aprobar todo o edita 'approved' en el plan.")
        return
    answer = input("\n¿Aplicar? [a]=todas, [n]=ninguna, o números separados por coma: ").strip().lower()
    if answer in {"a", "all", "todas", "s", "y"}:
        for item in plan:
            item.approved = True
    elif answer and answer not in {"n", "no", "ninguna"}:
        chosen = {int(x) for x in answer.replace(" ", "").split(",") if x.isdigit()}
        for i, item in enumerate(plan, 1):
            item.approved = i in chosen


def cmd_apply(args) -> int:
    plan_path = Path(args.plan)
    if not plan_path.exists():
        print(f"No existe {plan_path}. Ejecuta antes `gmail-subs scan`.")
        return 1
    plan = load_plan(plan_path)
    if not any(p.approved for p in plan):
        _confirm_plan(plan, args.yes)
    approved = [p for p in plan if p.approved]
    if not approved:
        print("Nada aprobado; no se ha tocado tu cuenta.")
        return 0
    client = None if args.dry_run else GmailClient(
        write=True, credentials_file=args.credentials, token_dir=args.token_dir)
    print(f"\nEjecutando {len(approved)} acción(es){' (dry-run)' if args.dry_run else ''}…")
    results = execute(client, plan, dry_run=args.dry_run)
    failed = [r for r in results if not r.ok]
    print(f"\nHecho: {len(results) - len(failed)} ok, {len(failed)} con error.")
    return 1 if failed else 0


def cmd_run(args) -> int:
    rc = cmd_scan(args)
    if rc:
        return rc
    args.plan = str(Path(args.out) / "plan.json")
    return cmd_apply(args)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="gmail-subs", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--credentials", default=None, help="OAuth client JSON (por defecto credentials.json)")
    p.add_argument("--token-dir", default=".", help="dónde guardar los tokens OAuth")
    sub = p.add_subparsers(dest="cmd", required=True)

    def scan_opts(sp):
        sp.add_argument("--days", type=int, default=90, help="ventana de análisis (días)")
        sp.add_argument("--max", type=int, default=None, help="máximo de correos a descargar")
        sp.add_argument("--out", default="output", help="carpeta de salida")
        sp.add_argument("--ai", action="store_true", help="revisar recomendaciones con Claude")
        sp.add_argument("--include-review", action="store_true",
                        help="incluir en el plan los remitentes con pocos datos")
        sp.add_argument("--protect", action="append",
                        help="emails/dominios que nunca se tocan (coma-separados; repetible)")

    s = sub.add_parser("scan", help="analizar y preparar el plan (solo lectura)")
    scan_opts(s)
    s.set_defaults(func=cmd_scan)

    a = sub.add_parser("apply", help="ejecutar el plan aprobado")
    a.add_argument("--plan", default="output/plan.json")
    a.add_argument("--dry-run", action="store_true", help="mostrar qué haría sin tocar Gmail")
    a.add_argument("--yes", action="store_true", help="aprobar todas las acciones sin preguntar")
    a.set_defaults(func=cmd_apply)

    r = sub.add_parser("run", help="scan + confirmación + apply")
    scan_opts(r)
    r.add_argument("--dry-run", action="store_true")
    r.add_argument("--yes", action="store_true")
    r.set_defaults(func=cmd_run)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
