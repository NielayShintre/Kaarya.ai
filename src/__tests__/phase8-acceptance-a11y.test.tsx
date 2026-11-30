import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { App } from '../App';
import { ILLUSTRATIONS, BRAND_CONFIG } from '../config/brand';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe('Phase 8 Acceptance, Illustration Consistency & Accessibility', () => {
  it('defines descriptive alt text and valid SVG sources for all 12 brand illustrations', () => {
    const keys = Object.keys(ILLUSTRATIONS) as Array<keyof typeof ILLUSTRATIONS>;
    expect(keys.length).toBe(12);
    for (const k of keys) {
      expect(ILLUSTRATIONS[k].src).toBeTruthy();
      expect(ILLUSTRATIONS[k].defaultAlt.length).toBeGreaterThan(8);
    }
    expect(BRAND_CONFIG.name).toBe('Kaarya.ai');
  });

  it('supports skip link, top navigation across Customer & Owner desks, and Escape closing slide-over modals', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url.startsWith('/api/status')) {
        return {
          ok: true,
          json: async () => ({
            mode: 'demo',
            voice_pipeline_ready: false,
            missing_voice_keys: ['LIVEKIT_API_KEY'],
            brand: {
              name: BRAND_CONFIG.name,
              tagline: BRAND_CONFIG.tagline,
              demo_business_name: BRAND_CONFIG.demoBusiness.name,
              timezone: 'Asia/Kolkata',
            },
            providers: {},
          }),
        } as Response;
      }
      if (url === '/api/owner/snapshot') {
        return {
          ok: true,
          json: async () => ({
            business: {
              id: 'biz-1',
              name: 'Shree Plumbing Services',
              timezone: 'Asia/Kolkata',
              operating_hours: { start: '09:00', end: '19:00' },
              autonomy_mode: 'balanced',
            },
            today_ist: '2026-11-30',
            overview: {
              new_enquiries_today: 1,
              confirmed_bookings_today: 1,
              jobs_requiring_attention: 0,
              active_jobs: 1,
            },
            todays_jobs: [
              {
                id: 'job-a11y',
                customer_id: 'c1',
                service_id: 's1',
                customer_name: 'Rohan Mehta',
                customer_phone: '+919820012345',
                service_name: 'Pipe leakage repair',
                technician_name: 'Vikram Kamble',
                assigned_technician_id: 't1',
                locality: 'Andheri West',
                scheduled_start: '2026-11-30T05:30:00+00:00',
                scheduled_end: '2026-11-30T06:30:00+00:00',
                status: 'assigned',
                public_token: 'tok-a11y',
                booking_mode: 'balanced',
                source: 'web_voice',
                created_at: '2026-11-30T04:00:00+00:00',
                updated_at: '2026-11-30T04:00:00+00:00',
              },
            ],
            jobs: [],
            conversations: [],
            attention_items: [],
            technicians: [],
            recent_events: [],
            services: [],
            areas: [],
            metrics: {
              eligible_conversion_pct: 100,
              eligible_enquiries: 1,
              conversation_confirmed_bookings: 1,
              total_enquiries: 1,
              confirmed_bookings: 1,
              attention_required: 0,
              avg_confirmation_seconds: 60,
              automated_eligible_pct: 100,
              assignment_conflicts: 0,
              abandoned_conversations: 0,
              incomplete_details_count: 0,
            },
          }),
        } as Response;
      }
      if (url === '/api/owner/jobs/job-a11y') {
        return {
          ok: true,
          json: async () => ({
            job: {
              id: 'job-a11y',
              customer_id: 'c1',
              service_id: 's1',
              customer_name: 'Rohan Mehta',
              customer_phone: '+919820012345',
              service_name: 'Pipe leakage repair',
              technician_name: 'Vikram Kamble',
              locality: 'Andheri West',
              scheduled_start: '2026-11-30T05:30:00+00:00',
              scheduled_end: '2026-11-30T06:30:00+00:00',
              status: 'assigned',
              booking_mode: 'balanced',
              source: 'web_voice',
              created_at: '2026-11-30T04:00:00+00:00',
              updated_at: '2026-11-30T04:00:00+00:00',
            },
            events: [],
            messages: [],
            eligible_technicians: [{ id: 't1', name: 'Vikram Kamble' }],
            allowed_transitions: ['in_progress', 'cancelled'],
          }),
        } as Response;
      }
      throw new Error(`Unexpected fetch: ${url}`);
    });

    window.history.pushState({}, '', '/');
    render(<App />);

    expect(screen.getByRole('link', { name: /Skip to main content/i }).getAttribute('href')).toBe('#main-content');
    expect(screen.getByText(BRAND_CONFIG.tagline)).toBeTruthy();

    fireEvent.click(screen.getByRole('link', { name: /Customer Desk/i }));
    await waitFor(() => expect(screen.getByText(/Aparna · Voice Reception Desk/i)).toBeTruthy());

    fireEvent.click(screen.getByRole('link', { name: /Owner Desk/i }));
    await waitFor(() => expect(screen.getByText('Owner Operations Desk')).toBeTruthy());

    fireEvent.click(screen.getByRole('button', { name: /Open Job/i }));
    await waitFor(() => expect(screen.getByRole('dialog', { name: /Job Details/i })).toBeTruthy());

    fireEvent.keyDown(window, { key: 'Escape' });
    await waitFor(() => expect(screen.queryByRole('dialog', { name: /Job Details/i })).toBeNull());
  });
});
