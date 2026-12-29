// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { useLogout, useMe } from './useAuth';

afterEach(() => vi.unstubAllGlobals());

// As in the app: the button lives in the sidebar, a child of the component that decides which screen to show.
function SidebarButton() {
  const logout = useLogout();
  return <button type="button" onClick={() => logout.mutate()}>Log out</button>;
}

function Screen() {
  const me = useMe();
  if (me.isPending) return <p>loading</p>;
  return me.data ? <SidebarButton /> : <p>login screen</p>;
}

it('returns to the login screen straight after logging out', async () => {
  let signedIn = true;
  vi.stubGlobal('fetch', vi.fn(async (url: string) => {
    const out = url.endsWith('/auth/logout');
    if (out) signedIn = false;
    const ok = signedIn || out;
    return new Response(JSON.stringify(ok ? { username: 'boss' } : { detail: 'Not signed in' }), { status: ok ? 200 : 401 });
  }));
  render(<QueryClientProvider client={new QueryClient()}><Screen /></QueryClientProvider>);
  fireEvent.click(await screen.findByText('Log out'));
  expect(await screen.findByText('login screen')).toBeTruthy();
});
