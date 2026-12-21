import { createContext, useCallback, useContext, useRef, useState } from "react";

const ToastCtx = createContext(() => {});
export const useToast = () => useContext(ToastCtx);

// toast("Saved") or toast({ text, tone: "error", action: { label: "Undo", run } })
export function ToastHost({ children }) {
  const [items, setItems] = useState([]);
  const seq = useRef(0);
  const close = useCallback((id) => setItems((xs) => xs.filter((x) => x.id !== id)), []);
  const show = useCallback((t) => {
    const item = typeof t === "string" ? { text: t } : t;
    const id = ++seq.current;
    setItems((xs) => [...xs.slice(-2), { tone: "success", ...item, id }]);
    setTimeout(() => close(id), item.action ? 7000 : 3500);
  }, [close]);
  const icon = { success: "bi-check-circle-fill", error: "bi-exclamation-circle-fill", info: "bi-info-circle-fill" };
  return (
    <ToastCtx.Provider value={show}>
      {children}
      <div className="rx-toasts" role="status" aria-live="polite">
        {items.map((t) => (
          <div key={t.id} className={"rx-toast rx-toast-" + t.tone}>
            <i className={"bi " + (icon[t.tone] || icon.info)} aria-hidden="true" />
            <span>{t.text}</span>
            {t.action && (
              <button type="button" className="rx-toast-act" onClick={() => { t.action.run(); close(t.id); }}>
                {t.action.label}
              </button>
            )}
            <button type="button" className="rx-toast-x" aria-label="Dismiss" onClick={() => close(t.id)}>
              <i className="bi bi-x-lg" aria-hidden="true" />
            </button>
          </div>
        ))}
      </div>
    </ToastCtx.Provider>
  );
}
