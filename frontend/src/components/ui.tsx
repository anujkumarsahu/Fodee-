import { forwardRef, useEffect, useId, useRef, type ButtonHTMLAttributes, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes } from "react";
import { create } from "zustand";
import { titleCase } from "@/lib/format";

/* ---------- Buttons ---------- */
type Variant = "primary" | "secondary" | "success" | "danger" | "outline";
export function Button({ variant = "primary", loading, children, className = "", ...rest }: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; loading?: boolean }) {
  return (
    <button {...rest} disabled={rest.disabled || loading} className={`btn-${variant} ${className}`}>
      {loading && <Spinner small />}
      {children}
    </button>
  );
}

/* ---------- Form fields ---------- */
interface FieldProps { label: string; error?: string; hint?: string }

export const Input = forwardRef<HTMLInputElement, InputHTMLAttributes<HTMLInputElement> & FieldProps>(function Input({ label, error, hint, className = "", ...rest }, ref) {
  const id = useId();
  return (
    <div className={className}>
      <label htmlFor={id} className="label">{label}</label>
      <input id={id} ref={ref} className="input" aria-invalid={!!error} aria-describedby={error ? `${id}-e` : undefined} {...rest} />
      {hint && !error && <p className="mt-1 text-xs text-muted">{hint}</p>}
      {error && <p id={`${id}-e`} role="alert" className="field-error">{error}</p>}
    </div>
  );
});

export const Select = forwardRef<HTMLSelectElement, SelectHTMLAttributes<HTMLSelectElement> & FieldProps>(function Select({ label, error, children, className = "", ...rest }, ref) {
  const id = useId();
  return (
    <div className={className}>
      <label htmlFor={id} className="label">{label}</label>
      <select id={id} ref={ref} className="input" aria-invalid={!!error} {...rest}>{children}</select>
      {error && <p role="alert" className="field-error">{error}</p>}
    </div>
  );
});

/* ---------- Cards, badges, states ---------- */
export const Card = ({ children, className = "" }: { children: ReactNode; className?: string }) => <div className={`card ${className}`}>{children}</div>;

const TONES: Record<string, string> = {
  approved: "bg-success/10 text-success-ink", successful: "bg-success/10 text-success-ink", paid: "bg-success/10 text-success-ink",
  completed: "bg-success/10 text-success-ink", reconciled: "bg-success/10 text-success-ink", active: "bg-success/10 text-success-ink",
  pending: "bg-warning/15 text-warning-ink", priced: "bg-info/10 text-info", processing: "bg-info/10 text-info",
  open: "bg-info/10 text-info", partially_refunded: "bg-warning/15 text-warning-ink", on_hold: "bg-warning/15 text-warning-ink",
  rejected: "bg-danger/10 text-danger-ink", failed: "bg-danger/10 text-danger-ink", suspended: "bg-danger/10 text-danger-ink",
  cancelled: "bg-gray-100 text-muted", refunded: "bg-gray-100 text-muted",
};
export const Badge = ({ value, tone }: { value: string; tone?: string }) => (
  <span className={`badge ${tone ?? TONES[value] ?? "bg-gray-100 text-muted"}`}>{titleCase(value)}</span>
);

export function Spinner({ small }: { small?: boolean }) {
  return <span role="status" aria-label="Loading" className={`inline-block animate-spin rounded-full border-2 border-brand border-t-transparent ${small ? "h-4 w-4" : "h-8 w-8"}`} />;
}
export const Loading = () => <div className="grid place-items-center py-16"><Spinner /></div>;
export const EmptyState = ({ title, hint, action }: { title: string; hint?: string; action?: ReactNode }) => (
  <div className="rounded-2xl border border-dashed border-line bg-white p-8 text-center">
    <p className="font-display text-lg text-navy">{title}</p>
    {hint && <p className="mt-1 text-sm text-muted">{hint}</p>}
    {action && <div className="mt-4">{action}</div>}
  </div>
);
export const ErrorState = ({ error, retry }: { error: unknown; retry?: () => void }) => (
  <div role="alert" className="rounded-2xl border border-danger/30 bg-danger/5 p-6 text-center">
    <p className="font-semibold text-danger-ink">Something went wrong</p>
    <p className="mt-1 text-sm text-muted">{error instanceof Error ? error.message : "Please try again."}</p>
    {retry && <Button variant="outline" className="mt-3" onClick={retry}>Try again</Button>}
  </div>
);

/* ---------- Modal & confirm (destructive actions always confirm) ---------- */
export function Modal({ open, title, onClose, children }: { open: boolean; title: string; onClose: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  const closeRef = useRef(onClose);
  closeRef.current = onClose; // always call the latest handler without re-running the focus effect
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && closeRef.current();
    document.addEventListener("keydown", onKey);
    ref.current?.focus(); // only when the dialog opens; a parent re-render must not steal focus from the field being typed in
    return () => document.removeEventListener("keydown", onKey);
  }, [open]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 grid place-items-end bg-black/40 p-0 sm:place-items-center sm:p-4" onMouseDown={onClose}>
      <div ref={ref} tabIndex={-1} role="dialog" aria-modal="true" aria-label={title}
        className="max-h-[92vh] w-full overflow-y-auto rounded-t-2xl bg-white p-5 shadow-xl sm:max-w-lg sm:rounded-2xl"
        onMouseDown={(e) => e.stopPropagation()}>
        <div className="mb-4 flex items-start justify-between gap-4">
          <h2 className="text-xl">{title}</h2>
          <button aria-label="Close" onClick={onClose} className="min-h-[44px] min-w-[44px] text-2xl leading-none text-muted">×</button>
        </div>
        {children}
      </div>
    </div>
  );
}

export function ConfirmDialog({ open, title, message, confirmLabel = "Confirm", danger, onConfirm, onCancel, loading }: {
  open: boolean; title: string; message: string; confirmLabel?: string; danger?: boolean; loading?: boolean; onConfirm: () => void; onCancel: () => void;
}) {
  return (
    <Modal open={open} title={title} onClose={onCancel}>
      <p className="text-muted">{message}</p>
      <div className="mt-5 flex justify-end gap-2">
        <Button variant="outline" onClick={onCancel}>Cancel</Button>
        <Button variant={danger ? "danger" : "primary"} loading={loading} onClick={onConfirm}>{confirmLabel}</Button>
      </div>
    </Modal>
  );
}

/* ---------- Toasts ---------- */
interface Toast { id: number; kind: "success" | "error"; text: string }
export const useToasts = create<{ items: Toast[]; push: (kind: Toast["kind"], text: string) => void; dismiss: (id: number) => void }>((set) => ({
  items: [],
  push: (kind, text) => {
    const id = Date.now() + Math.random();
    set((s) => ({ items: [...s.items, { id, kind, text }] }));
    setTimeout(() => set((s) => ({ items: s.items.filter((t) => t.id !== id) })), 5000);
  },
  dismiss: (id) => set((s) => ({ items: s.items.filter((t) => t.id !== id) })),
}));
export const toast = { success: (t: string) => useToasts.getState().push("success", t), error: (t: string) => useToasts.getState().push("error", t) };

export function Toaster() {
  const { items, dismiss } = useToasts();
  return (
    <div aria-live="polite" className="pointer-events-none fixed inset-x-0 bottom-4 z-[60] flex flex-col items-center gap-2 px-4">
      {items.map((t) => (
        <button key={t.id} onClick={() => dismiss(t.id)}
          className={`pointer-events-auto max-w-md rounded-xl px-4 py-3 text-left text-sm font-medium text-white shadow-lg ${t.kind === "success" ? "bg-success" : "bg-danger"}`}>
          {t.text}
        </button>
      ))}
    </div>
  );
}

/* ---------- Data table (card layout on mobile) ---------- */
export interface Column<T> { header: string; cell: (row: T) => ReactNode; className?: string }
export function DataTable<T extends { id: number | string }>({ rows, columns, empty }: { rows: T[]; columns: Column<T>[]; empty?: ReactNode }) {
  if (rows.length === 0) return <>{empty ?? <EmptyState title="Nothing here yet" />}</>;
  return (
    <>
      <div className="hidden overflow-x-auto rounded-2xl border border-line bg-white md:block">
        <table className="w-full text-left text-sm">
          <thead className="bg-gray-50 text-xs uppercase tracking-wide text-muted">
            <tr>{columns.map((c) => <th key={c.header} scope="col" className="px-4 py-3 font-semibold">{c.header}</th>)}</tr>
          </thead>
          <tbody className="divide-y divide-line">
            {rows.map((r) => <tr key={r.id}>{columns.map((c) => <td key={c.header} className={`px-4 py-3 ${c.className ?? ""}`}>{c.cell(r)}</td>)}</tr>)}
          </tbody>
        </table>
      </div>
      <ul className="space-y-3 md:hidden">
        {rows.map((r) => (
          <li key={r.id} className="card space-y-1.5 text-sm">
            {columns.map((c) => (
              <div key={c.header} className="flex justify-between gap-3">
                <span className="text-muted">{c.header}</span><span className="text-right font-medium">{c.cell(r)}</span>
              </div>
            ))}
          </li>
        ))}
      </ul>
    </>
  );
}

export const PageHeader = ({ title, subtitle, action }: { title: string; subtitle?: string; action?: ReactNode }) => (
  <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
    <div><h1 className="text-2xl sm:text-3xl">{title}</h1>{subtitle && <p className="mt-1 text-muted">{subtitle}</p>}</div>
    {action}
  </div>
);

export const Stat = ({ label, value, hint }: { label: string; value: ReactNode; hint?: string }) => (
  <Card><p className="text-sm text-muted">{label}</p><p className="mt-1 font-display text-2xl text-navy">{value}</p>{hint && <p className="mt-1 text-xs text-muted">{hint}</p>}</Card>
);
