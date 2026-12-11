import '@testing-library/jest-dom/vitest';
import { afterEach, beforeEach, vi } from 'vitest';
import { cleanup } from '@testing-library/react';
import { transport } from '../api/client';
import { useSession } from '../stores/session';
import { useChat } from '../stores/chat';

Object.defineProperty(window, 'matchMedia', {
  writable: true,
  value: vi.fn().mockImplementation((query: string) => ({
    matches: false,
    media: query,
    onchange: null,
    addListener: vi.fn(),
    removeListener: vi.fn(),
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    dispatchEvent: vi.fn(),
  })),
});
globalThis.ResizeObserver = class {
  observe() {}
  unobserve() {}
  disconnect() {}
};
Element.prototype.scrollIntoView = vi.fn();
const originalStyle = window.getComputedStyle;
window.getComputedStyle = (element) => originalStyle(element);

beforeEach(() => {
  useSession.getState().clear();
  useChat.getState().reset();
  // A missing mock is a failing test, never a live Java/model request.
  transport.defaults.adapter = async () => {
    throw new Error('Unexpected HTTP request in offline test');
  };
  vi.stubGlobal(
    'fetch',
    vi.fn(() =>
      Promise.reject(new Error('Real fetch forbidden in unit tests')),
    ),
  );
  vi.spyOn(XMLHttpRequest.prototype, 'send').mockImplementation(() => {
    throw new Error('Real XHR forbidden in unit tests');
  });
});
afterEach(() => {
  cleanup();
  useSession.getState().clear();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});
