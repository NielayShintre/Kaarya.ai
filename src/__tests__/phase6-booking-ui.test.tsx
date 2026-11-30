import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { CustomerBookPage } from '../pages/CustomerBookPage';
import { PublicBookingPage } from '../pages/PublicBookingPage';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe('Phase 6 PublicBookingPage & CustomerBookPage', () => {
  it('renders scoped confirmation fields on /booking/:token and distinguishes pending_review and 404', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith('/tok-xyz')) {
        return {
          ok: true,
          json: async () => ({
            public_token: 'tok-xyz',
            customer_first_name: 'Rohan',
            service_name: 'Pipe leakage repair',
            locality: 'Andheri West',
            scheduled_start: '2026-12-05T05:30:00Z',
            scheduled_end: '2026-12-05T06:30:00Z',
            technician_first_name: 'Imran',
            status: 'assigned',
          }),
        } as Response;
      }
      if (url.endsWith('/tok-pending')) {
        return {
          ok: true,
          json: async () => ({
            public_token: 'tok-pending',
            customer_first_name: 'Kabir',
            service_name: 'Drain blockage',
            locality: 'Bandra West',
            scheduled_start: '2026-12-05T06:30:00Z',
            scheduled_end: '2026-12-05T07:30:00Z',
            technician_first_name: null,
            status: 'pending_review',
          }),
        } as Response;
      }
      return { ok: false, status: 404, json: async () => ({ detail: 'Not found' }) } as Response;
    });

    const { unmount } = render(
      <MemoryRouter initialEntries={['/booking/tok-xyz']}>
        <Routes>
          <Route path="/booking/:token" element={<PublicBookingPage />} />
        </Routes>
      </MemoryRouter>
    );

    await waitFor(() => expect(screen.getByText('Booking Confirmed')).toBeTruthy());
    expect(screen.getByText(/Booking tok-xyz/)).toBeTruthy();
    expect(screen.getByText('Rohan')).toBeTruthy();
    expect(screen.getAllByText('Pipe leakage repair').length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText('Andheri West')).toBeTruthy();
    expect(screen.getByText(/Imran \(Assigned Plumber\)/)).toBeTruthy();
    expect(screen.getAllByText('Technician assigned').length).toBeGreaterThanOrEqual(1);
    unmount();

    const p = render(
      <MemoryRouter initialEntries={['/booking/tok-pending']}>
        <Routes>
          <Route path="/booking/:token" element={<PublicBookingPage />} />
        </Routes>
      </MemoryRouter>
    );
    await waitFor(() => expect(screen.getByText('Request Saved for Owner Review')).toBeTruthy());
    expect(screen.queryByText('Booking Confirmed')).toBeNull();
    p.unmount();

    render(
      <MemoryRouter initialEntries={['/booking/missing']}>
        <Routes>
          <Route path="/booking/:token" element={<PublicBookingPage />} />
        </Routes>
      </MemoryRouter>
    );
    await waitFor(() => expect(screen.getByText('Booking reference not found')).toBeTruthy());
  });

  it('supports AppointmentSlot -> BookingSummary confirmation -> /booking/:token link, escalation card, and mic denial fallback', async () => {
    let step = 0;
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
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
        step += 1;
        if (step === 1) {
          return {
            ok: true,
            json: async () => ({
              conversation_id: 'c1',
              outcome: 'needs_info',
              reply: 'Slots:',
              missing_fields: ['selected_slot'],
              available_slots: ['2026-12-05T11:00:00+05:30'],
              state: { service_requested: 'Pipe leakage repair', locality: 'Andheri West', service_address: 'Flat 1', customer_name: 'Rohan', customer_phone: '+919820012345' },
            }),
          } as Response;
        }
        if (step === 2) {
          return {
            ok: true,
            json: async () => ({
              conversation_id: 'c1',
              outcome: 'awaiting_confirmation',
              reply: 'Confirm karein?',
              available_slots: [],
              state: { service_requested: 'Pipe leakage repair', locality: 'Andheri West', service_address: 'Flat 1', customer_name: 'Rohan', customer_phone: '+919820012345', selected_slot: '2026-12-05T11:00:00+05:30' },
            }),
          } as Response;
        }
        if (step === 3) {
          return {
            ok: true,
            json: async () => ({
              conversation_id: 'c1',
              outcome: 'booked',
              reply: 'Confirmed!',
              public_token: 'tok-live-6',
              available_slots: [],
            }),
          } as Response;
        }
        return {
          ok: true,
          json: async () => ({
            conversation_id: 'c2',
            outcome: 'escalated',
            reason: 'gas_hazard',
            reply: 'Call 1906.',
            available_slots: [],
          }),
        } as Response;
      }
      throw new Error(`Unexpected fetch: ${url}`);
    });

    Object.defineProperty(navigator, 'mediaDevices', {
      configurable: true,
      value: { getUserMedia: vi.fn().mockRejectedValue(new Error('Permission denied')) },
    });

    render(
      <MemoryRouter>
        <CustomerBookPage />
      </MemoryRouter>
    );

    // Microphone permission denied opens text fallback cleanly
    fireEvent.click(screen.getByRole('button', { name: /Talk to Kaarya\.ai/i }));
    await waitFor(() => expect(screen.getByText(/Microphone access needed/i)).toBeTruthy());

    fireEvent.change(screen.getByLabelText(/Text Fallback/i), { target: { value: 'Pipe leak Andheri West' } });
    fireEvent.click(screen.getByRole('button', { name: /^Send$/i }));

    await waitFor(() => expect(screen.getByRole('button', { name: /5 Dec/i })).toBeTruthy());
    fireEvent.click(screen.getByRole('button', { name: /5 Dec/i }));

    await waitFor(() => expect(screen.getByRole('button', { name: /Confirm Appointment/i })).toBeTruthy());
    fireEvent.click(screen.getByRole('button', { name: /Confirm Appointment/i }));

    await waitFor(() => expect(screen.getByText('Booking confirmed')).toBeTruthy());
    const link = screen.getByRole('link', { name: /View Confirmation Page/i });
    expect(link.getAttribute('href')).toBe('/booking/tok-live-6');

    fireEvent.click(screen.getByRole('button', { name: /New Request/i }));
    fireEvent.click(screen.getByRole('button', { name: /Kitchen mein gas cylinder ki smell hai/i }));
    await waitFor(() => expect(screen.getByText(/Safety Alert — Immediate Action Needed/i)).toBeTruthy());
    expect(screen.queryByText(/out_of_area|gas_hazard/)).toBeNull();
  });

  it('shows friendly copy without raw tool keys when locality is outside coverage', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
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
      return {
        ok: true,
        json: async () => ({
          conversation_id: 'c-ooa',
          outcome: 'escalated',
          reason: 'out_of_area',
          reply: 'Maaf kijiye, Worli abhi hamare service area mein nahi aata hai.',
          available_slots: [],
        }),
      } as Response;
    });

    render(
      <MemoryRouter>
        <CustomerBookPage />
      </MemoryRouter>
    );

    fireEvent.click(screen.getByRole('button', { name: /Type instead/i }));
    fireEvent.change(screen.getByLabelText(/Text Fallback/i), { target: { value: 'Main Worli mein rehta hoon' } });
    fireEvent.click(screen.getByRole('button', { name: /^Send$/i }));

    await waitFor(() => expect(screen.getByText('Outside Current Service Area')).toBeTruthy());
    expect(screen.getByText('Owner notified')).toBeTruthy();
    expect(screen.queryByText(/out_of_area/)).toBeNull();
  });

  it('hides internal LLM degradation notices and highlights selected slot without double-click duplicate requests', async () => {
    let textTurnCalls = 0;
    let resolveSecondTurn!: (val: Response) => void;
    const secondTurnPromise = new Promise<Response>((resolve) => {
      resolveSecondTurn = resolve;
    });
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url.startsWith('/api/status')) {
        return {
          ok: true,
          json: async () => ({
            mode: 'live',
            voice_pipeline_ready: true,
            missing_voice_keys: [],
            brand: { name: 'Kaarya.ai', tagline: 'x', demo_business_name: 'Shree Plumbing Services', timezone: 'Asia/Kolkata' },
            providers: {
              gemini: {
                configured: true,
                status: 'degraded',
                message: 'Primary Gemini unavailable — continuing with sarvam-105b.',
              },
            },
          }),
        } as Response;
      }
      if (url === '/api/conversation/text-turn') {
        textTurnCalls += 1;
        if (textTurnCalls === 1) {
          return {
            ok: true,
            json: async () => ({
              conversation_id: 'c-lock',
              outcome: 'needs_info',
              reply: 'Slots:',
              missing_fields: ['selected_slot'],
              available_slots: ['2026-12-05T11:00:00+05:30', '2026-12-05T12:00:00+05:30'],
              state: { service_requested: 'Drain blockage', locality: 'Bandra West', service_address: 'Flat 402', customer_name: 'Rahul', customer_phone: '+917208712575' },
            }),
          } as Response;
        }
        return secondTurnPromise;
      }
      throw new Error(`Unexpected fetch: ${url}`);
    });

    render(
      <MemoryRouter>
        <CustomerBookPage />
      </MemoryRouter>
    );

    await waitFor(() => expect(screen.getByText('Live Voice Mode')).toBeTruthy());
    expect(screen.queryByText(/LLM Notice/i)).toBeNull();
    expect(screen.queryByText(/sarvam-105b/i)).toBeNull();
    expect(screen.queryByText(/Primary Gemini unavailable/i)).toBeNull();

    fireEvent.click(screen.getByRole('button', { name: /Type instead/i }));
    fireEvent.change(screen.getByLabelText(/Text Fallback/i), { target: { value: 'Drain blockage Bandra West' } });
    fireEvent.click(screen.getByRole('button', { name: /^Send$/i }));

    const slotBtn = await screen.findByRole('button', { name: /5 Dec.*11:00/i });
    fireEvent.click(slotBtn);
    fireEvent.click(slotBtn);

    expect(slotBtn.getAttribute('aria-pressed')).toBe('true');
    expect(textTurnCalls).toBe(2);

    resolveSecondTurn({
      ok: true,
      json: async () => ({
        conversation_id: 'c-lock',
        outcome: 'awaiting_confirmation',
        reply: 'Confirm?',
        available_slots: ['2026-12-05T11:00:00+05:30', '2026-12-05T12:00:00+05:30'],
        state: {
          service_requested: 'Drain blockage',
          locality: 'Bandra West',
          service_address: 'Flat 402',
          customer_name: 'Rahul',
          customer_phone: '+917208712575',
          selected_slot: '2026-12-05T11:00:00+05:30',
        },
      }),
    } as Response);

    await waitFor(() => expect(screen.getByRole('button', { name: /Confirm Appointment/i })).toBeTruthy());
  });
});
