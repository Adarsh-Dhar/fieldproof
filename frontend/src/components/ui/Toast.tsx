import {
  createContext, useCallback, useContext, useRef, useState,
  type ReactNode,
} from "react";
import { CheckCircle2, XCircle, Info } from "lucide-react";

export interface ToastItem {
  id: number; kind: "success" | "error" | "info"; text: string;
}

const ToastContext = createContext<(kind: ToastItem["kind"], text: string) => void>(
  () => {});

/** Toast notifications. Wrap the app (or a subtree) in <ToastProvider/> and
 *  call useToast().push("success", "Saved.") anywhere below it. */
export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([]);
  const idRef = useRef(0);

  const push = useCallback((kind: ToastItem["kind"], text: string) => {
    const id = ++idRef.current;
    setItems((xs) => [...xs, { id, kind, text }]);
    setTimeout(() => setItems((xs) => xs.filter((t) => t.id !== id)), 5000);
  }, []);

  const dismiss = useCallback((id: number) =>
    setItems((xs) => xs.filter((t) => t.id !== id)), []);

  return (
    <ToastContext.Provider value={push}>
      {children}
      <div className="toast-stack" role="status" aria-live="polite">
        {items.map((t) => (
          <div key={t.id} className={`toast toast-${t.kind}`}>
            {t.kind === "success" && <CheckCircle2 size={16} aria-hidden />}
            {t.kind === "error" && <XCircle size={16} aria-hidden />}
            {t.kind === "info" && <Info size={16} aria-hidden />}
            <span>{t.text}</span>
            <button className="toast-close" aria-label="Dismiss"
                    onClick={() => dismiss(t.id)}>×</button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast() {
  return useContext(ToastContext);
}
