import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { MemoryRouter } from 'react-router-dom';
import { CustomerBookPage } from '../pages/CustomerBookPage';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe('Phase 5 CustomerBookPage Text Fallback', () => {
  it('submits turns to /api/conversation/text-turn, offers clickable slots, and shows confirmation ref', async () => {
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url.startsWith('/api/status')) {
        return {
          ok: true,
          json: async () => ({
            mode: 'demo',
            voice_pipeline_ready: false,
            missing_voice_keys: ['LIVEKIT_API_KEY'],
            brand: { name: 'Kaarya.ai', tagline: 'x', demo_business_name: 'Shree Plumbing Services', timezone: 'Asia/Kolkata' },
            providers: {},
          }),
        } as Response;
      }
      if (url === '/api/conversation/text-turn') {
        const callNum = fetchMock.mock.calls.filter(([u]) => String(u) === '/api/conversation/text-turn').length;
        return {
          ok: true,
          json: async () =>
            callNum === 1
              ? {
                  conversation_id: 'conv-1',
                  outcome: 'needs_info',
                  reply: 'Yeh slots available hain:',
                  available_slots: ['2026-12-05T11:00:00+05:30'],
                }
              : {
                  conversation_id: 'conv-1',
                  outcome: 'booked',
                  reply: 'Booking confirm ho gayi hai.',
                  public_token: 'tok-abc-123',
                  available_slots: [],
                },
        } as Response;
      }
      throw new Error(`Unexpected fetch: ${url}`);
    });

    render(
      <MemoryRouter>
        <CustomerBookPage />
      </MemoryRouter>
    );

    fireEvent.click(screen.getByRole('button', { name: /Type instead/i }));
    fireEvent.change(screen.getByLabelText(/Text Fallback/i), { target: { value: 'Pipe leak Andheri West' } });
    fireEvent.click(screen.getByRole('button', { name: /^Send$/i }));

    await waitFor(() => expect(screen.getByText('Yeh slots available hain:')).toBeTruthy());
    const slotBtn = screen.getByRole('button', { name: /5 Dec/i });
    fireEvent.click(slotBtn);

    await waitFor(() => expect(screen.getByText(/Booking confirmed/i)).toBeTruthy());
    expect(screen.getByText('tok-abc-123')).toBeTruthy();
  });
});
