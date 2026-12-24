import { createContext, useCallback, useContext, useState } from 'react';
import { AlertCircle, CheckCircle2, Info, X } from 'lucide-react';

type ToastVariant = 'success' | 'error' | 'info';

interface ToastItem {
  id: number;
  variant: ToastVariant;
  message: string;
}

interface ToastContextValue {
  pushToast: (message: string, variant?: ToastVariant) => void;
}

const ToastContext = createContext<ToastContextValue>({
  pushToast: () => undefined,
});

export function useToast() {
  return useContext(ToastContext);
}

export function ToastProvider({ children }: { children: React.ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([]);

  const pushToast = useCallback((message: string, variant: ToastVariant = 'success') => {
    const id = Date.now() + Math.floor(Math.random() * 1000);
    setItems((prev) => [...prev.slice(-3), { id, variant, message }]);
    window.setTimeout(() => {
      setItems((prev) => prev.filter((item) => item.id !== id));
    }, 3600);
  }, []);

  return (
    <ToastContext.Provider value={{ pushToast }}>
      {children}
      <div className="pointer-events-none fixed right-5 top-5 z-50 flex flex-col gap-2.5">
        {items.map((item) => (
          <div
            key={item.id}
            role="status"
            className={`pointer-events-auto flex max-w-sm items-center gap-2.5 rounded-xl border bg-white/95 px-4 py-3 text-xs font-medium shadow-[0_8px_24px_rgba(15,23,42,0.12)] backdrop-blur-sm transition-all ${
              item.variant === 'error'
                ? 'border-rose-200/90 text-rose-800'
                : item.variant === 'info'
                  ? 'border-blue-200/90 text-[#1E3A8A]'
                  : 'border-emerald-200/90 text-emerald-900'
            }`}
          >
            {item.variant === 'error' ? (
              <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-rose-50 text-rose-600">
                <AlertCircle className="h-3.5 w-3.5" />
              </span>
            ) : item.variant === 'info' ? (
              <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-blue-50 text-[#1E40AF]">
                <Info className="h-3.5 w-3.5" />
              </span>
            ) : (
              <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-emerald-50 text-emerald-600">
                <CheckCircle2 className="h-3.5 w-3.5" />
              </span>
            )}
            <span className="flex-1 leading-snug">{item.message}</span>
            <button
              type="button"
              aria-label="关闭通知"
              onClick={() => setItems((prev) => prev.filter((t) => t.id !== item.id))}
              className="rounded-md p-0.5 text-slate-400 transition-colors hover:bg-slate-100 hover:text-slate-600"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}
