import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { OwnerDashboardPage } from '../pages/OwnerDashboardPage';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const SNAPSHOT_MOCK = {
  business: {
    id: 'biz-1',
    name: 'Shree Plumbing Services',
    timezone: 'Asia/Kolkata',
    operating_hours: { start: '09:00', end: '19:00' },
    autonomy_mode: 'balanced',
  },
  today_ist: '2026-11-30',
  overview: {
    new_enquiries_today: 3,
    confirmed_bookings_today: 2,
    jobs_requiring_attention: 1,
    active_jobs: 2,
  },
  todays_jobs: [
    {
      id: 'job-1',
      customer_id: 'cust-1',
      service_id: 'svc-1',
      conversation_id: 'conv-1',
      customer_name: 'Rohan Mehta',
      customer_phone: '+919820012345',
      service_name: 'Pipe leakage repair',
      duration_minutes: 60,
      technician_name: 'Vikram Kamble',
      technician_phone: '+91 90000 00000',
      assigned_technician_id: 'tech-1',
      issue_description: 'Kitchen pipe leak',
      service_address: 'Flat 402, Sea Breeze',
      locality: 'Andheri West',
      scheduled_start: '2026-11-30T05:30:00+00:00',
      scheduled_end: '2026-11-30T06:30:00+00:00',
      status: 'assigned',
      public_token: 'tok-rohan',
      booking_mode: 'balanced',
      source: 'web_voice',
      created_at: '2026-11-30T04:00:00+00:00',
      updated_at: '2026-11-30T04:01:00+00:00',
    },
  ],
  jobs: [],
  conversations: [
    {
      id: 'conv-1',
      channel: 'web_voice',
      language: 'hinglish',
      status: 'completed',
      structured_state: {
        customer_name: 'Rohan Mehta',
        service_requested: 'Pipe leakage repair',
        locality: 'Andheri West',
      },
      created_at: '2026-11-30T03:58:00+00:00',
      updated_at: '2026-11-30T04:01:00+00:00',
    },
  ],
  attention_items: [
    {
      id: 'job-pending',
      kind: 'job',
      job_id: 'job-pending',
      conversation_id: null,
      title: 'Tap installation or replacement · Demo Customer D',
      reason: 'Awaiting owner confirmation & technician dispatch',
      customer_summary: 'Goregaon West · Tomorrow 3:00 pm IST',
      urgent: false,
      created_at: '2026-11-30T03:00:00+00:00',
    },
  ],
  technicians: [
    {
      id: 'tech-1',
      name: 'Vikram Kamble',
      phone: '+91 90000 00000',
      active: true,
      service_ids: ['svc-1'],
      specialties: ['Pipe leakage repair'],
      start_time: '09:00',
      end_time: '19:00',
      jobs_today_count: 1,
      busy_now: false,
      status: 'assigned',
      availability_label: '1 job today · 09:00–19:00 IST',
    },
  ],
  recent_events: [
    {
      id: 'ev-1',
      job_id: 'job-1',
      event_type: 'booking_created',
      actor_type: 'agent',
      payload: { to: 'assigned' },
      created_at: '2026-11-30T04:01:00+00:00',
      locality: 'Andheri West',
      service_name: 'Pipe leakage repair',
      customer_name: 'Rohan Mehta',
    },
  ],
  services: [
    { id: 'svc-1', name: 'Pipe leakage repair', duration_minutes: 60, active: true },
  ],
  areas: [
    { id: 'area-1', locality_name: 'Andheri West', aliases: ['lokhandwala'], active: true },
  ],
  metrics: {
    eligible_conversion_pct: 50.0,
    eligible_enquiries: 2,
    conversation_confirmed_bookings: 1,
    total_enquiries: 3,
    confirmed_bookings: 2,
    attention_required: 1,
    avg_confirmation_seconds: 120.5,
    automated_eligible_pct: 100.0,
    assignment_conflicts: 0,
    abandoned_conversations: 0,
    incomplete_details_count: 0,
  },
};

describe('Phase 7 OwnerDashboardPage', () => {
  it('renders KPIs, schedule, attention queue, job detail drawer, metrics tab, and business settings mutations', async () => {
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input);
      if (url === '/api/owner/snapshot') {
        return { ok: true, json: async () => SNAPSHOT_MOCK } as Response;
      }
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
      if (url === '/api/owner/jobs/job-1') {
        return {
          ok: true,
          json: async () => ({
            job: SNAPSHOT_MOCK.todays_jobs[0],
            events: SNAPSHOT_MOCK.recent_events,
            messages: [
              { speaker: 'customer', transcript: 'Andheri West mein pipe leak hai', source: 'voice_transcript', created_at: '2026-11-30T03:59:00+00:00' },
            ],
            eligible_technicians: [{ id: 'tech-1', name: 'Vikram Kamble' }, { id: 'tech-2', name: 'Imran Shaikh' }],
            allowed_transitions: ['in_progress', 'cancelled'],
          }),
        } as Response;
      }
      if (url === '/api/owner/jobs/job-1/status' && init?.method === 'POST') {
        return { ok: true, json: async () => ({ ok: true, status: 'in_progress' }) } as Response;
      }
      if (url === '/api/owner/business' && init?.method === 'PATCH') {
        return { ok: true, json: async () => ({ ok: true, business: { ...SNAPSHOT_MOCK.business, autonomy_mode: 'conservative' } }) } as Response;
      }
      throw new Error(`Unexpected fetch: ${url}`);
    });

    render(
      <MemoryRouter>
        <OwnerDashboardPage />
      </MemoryRouter>
    );

    await waitFor(() => expect(screen.getByText('Shree Plumbing Services')).toBeTruthy());
    expect(screen.getByText('New Enquiries Today')).toBeTruthy();
    expect(screen.getByText(/Tap installation or replacement · Demo Customer D/)).toBeTruthy();
    expect(screen.getAllByText('Vikram Kamble').length).toBeGreaterThanOrEqual(1);

    // Open Job Detail Drawer -> trigger status transition
    fireEvent.click(screen.getByRole('button', { name: /Open Job/i }));
    await waitFor(() => expect(screen.getByText('Job Dispatch Detail')).toBeTruthy());
    expect(screen.getByText(/Flat 402, Sea Breeze/)).toBeTruthy();
    expect(screen.getByText(/Andheri West mein pipe leak hai/)).toBeTruthy();

    fireEvent.click(screen.getByRole('button', { name: /Start Job/i }));
    await waitFor(() =>
      expect(fetchMock).toHaveBeenCalledWith(
        '/api/owner/jobs/job-1/status',
        expect.objectContaining({ method: 'POST' })
      )
    );
    fireEvent.click(screen.getByRole('button', { name: /Close job panel/i }));

    // Product Metrics tab
    fireEvent.click(screen.getByRole('tab', { name: /Product Metrics/i }));
    await waitFor(() => expect(screen.getByText('50%')).toBeTruthy());
    expect(screen.getByText(/Telephone\/PSTN missed-call claims are excluded/i)).toBeTruthy();

    // Business Settings tab -> Autonomy toggle
    fireEvent.click(screen.getByRole('tab', { name: /Business Settings/i }));
    await waitFor(() => expect(screen.getByText('Covered Service Areas')).toBeTruthy());
    fireEvent.click(screen.getAllByRole('button', { name: /Conservative/i })[0]);
    await waitFor(() =>
      expect(fetchMock).toHaveBeenCalledWith(
        '/api/owner/business',
        expect.objectContaining({ method: 'PATCH' })
      )
    );
  });
});
