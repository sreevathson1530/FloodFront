import { createContext, useContext, useEffect, useState, type ReactNode } from 'react';
import { serverNow } from './clock';

// One shared ticker on the server's clock, aligned to whole seconds, so the IST clock and every
// "12 s ago" move together. Only components that call useNow() re-render on each tick.
const NowContext = createContext<number | null>(null);

export function NowProvider({ children }: { children: ReactNode }) {
  const [now, setNow] = useState(() => serverNow());
  useEffect(() => {
    let id = 0;
    const tick = () => {
      const n = serverNow();
      setNow(n);
      id = window.setTimeout(tick, 1000 - (n % 1000) + 5);
    };
    tick();
    return () => window.clearTimeout(id);
  }, []);
  return <NowContext.Provider value={now}>{children}</NowContext.Provider>;
}

export function useNow(): number {
  return useContext(NowContext) ?? serverNow();
}
