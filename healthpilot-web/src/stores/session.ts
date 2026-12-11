import { create } from 'zustand';
import type { Tokens } from '../types/api';

interface Session {
  tokens: Tokens | null;
  email: string;
  generation: number;
  start: (tokens: Tokens, email: string) => void;
  rotate: (tokens: Tokens, generation: number) => void;
  clear: () => void;
}
// Deliberately no persist middleware: credentials and health data never enter browser storage.
export const useSession = create<Session>((set) => ({
  tokens: null,
  email: '',
  generation: 0,
  start: (tokens, email) =>
    set((s) => ({ tokens, email, generation: s.generation + 1 })),
  rotate: (tokens, generation) =>
    set((s) => (s.generation === generation ? { tokens } : {})),
  clear: () =>
    set((s) => ({ tokens: null, email: '', generation: s.generation + 1 })),
}));
