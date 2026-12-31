import { create } from 'zustand';
import { useSession } from './session';

export const useNotifications = create<{
  count: number | null;
  revision: number;
  refresh: () => void;
}>((set) => ({
  count: null,
  revision: 0,
  refresh: () => set((state) => ({ revision: state.revision + 1 })),
}));
useSession.subscribe((state, previous) => {
  if (state.generation !== previous.generation)
    useNotifications.setState({ count: null });
});
