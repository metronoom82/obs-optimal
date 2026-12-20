import { useContext } from 'react';
import { AppContext } from '@/context/context';
import type { AppContextValue } from '@/context/context';

export function useApp(): AppContextValue {
  const ctx = useContext(AppContext);
  if (!ctx) {
    throw new Error('useApp moet binnen <AppProvider> worden gebruikt.');
  }
  return ctx;
}
