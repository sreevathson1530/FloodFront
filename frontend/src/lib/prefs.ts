import { useCallback, useSyncExternalStore } from 'react';

// Per-screen preferences kept in localStorage: theme (dark by default) and the alert-sound mute.
type Listener = () => void;
const listeners = new Set<Listener>();

function read(key: string): string | null {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}

function write(key: string, value: string): void {
  try {
    window.localStorage.setItem(key, value);
  } catch {
    // private mode or storage full: the preference lasts for this page only
  }
  listeners.forEach((l) => l());
}

function subscribe(l: Listener) {
  listeners.add(l);
  return () => listeners.delete(l);
}

export type Theme = 'dark' | 'light';

export function applyTheme(theme: Theme) {
  document.documentElement.dataset.theme = theme;
}

export function useTheme(): [Theme, () => void] {
  const theme = useSyncExternalStore(subscribe, () => (read('ff-theme') === 'light' ? 'light' : 'dark'));
  const toggle = useCallback(() => {
    const next: Theme = theme === 'dark' ? 'light' : 'dark';
    applyTheme(next);
    write('ff-theme', next);
  }, [theme]);
  return [theme, toggle];
}

export function useMuted(): [boolean, () => void] {
  const muted = useSyncExternalStore(subscribe, () => read('ff-muted') === '1');
  const toggle = useCallback(() => write('ff-muted', muted ? '0' : '1'), [muted]);
  return [muted, toggle];
}
