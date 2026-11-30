import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { MemoryRouter } from 'react-router-dom';
import { BRAND_CONFIG } from '../config/brand';
import {
  AppointmentSlot,
  StatusBadge,
  type BookingStatus,
} from '../components';
import { CustomerBookPage } from '../pages/CustomerBookPage';
import { WelcomePage } from '../pages/WelcomePage';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe('Phase 2 Design System & UI Components', () => {
  it('renders every booking status with accessible text label and icon', () => {
    const statuses: Array<[BookingStatus, string]> = [
      ['pending_review', 'Needs review'],
      ['confirmed', 'Confirmed'],
      ['assigned', 'Technician assigned'],
      ['in_progress', 'In progress'],
      ['completed', 'Completed'],
      ['cancelled', 'Cancelled'],
    ];

    render(
      <div>
        {statuses.map(([st]) => (
          <StatusBadge key={st} status={st} />
        ))}
      </div>
    );

    for (const [, label] of statuses) {
      expect(screen.getByText(label)).toBeTruthy();
    }
  });

  it('triggers selection callback on AppointmentSlot click', () => {
    const onSelect = vi.fn();
    render(
      <AppointmentSlot
        id="slot-1"
        dateLabel="Today"
        timeRange="4:00 PM – 6:00 PM IST"
        selected={false}
        onSelect={onSelect}
      />
    );

    fireEvent.click(screen.getByRole('button'));
    expect(onSelect).toHaveBeenCalledWith('slot-1');
  });

  it('renders /book with central brand config, coverage areas, and interactive Hinglish sample chips', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue({
      ok: true,
      json: async () => ({
        mode: 'demo',
        voice_pipeline_ready: false,
        missing_voice_keys: ['LIVEKIT_API_KEY'],
        brand: {
          name: BRAND_CONFIG.name,
          tagline: BRAND_CONFIG.tagline,
          demo_business_name: BRAND_CONFIG.demoBusiness.name,
          timezone: BRAND_CONFIG.demoBusiness.timezone,
        },
        providers: {},
      }),
    } as Response);

    render(
      <MemoryRouter>
        <CustomerBookPage />
      </MemoryRouter>
    );

    expect(screen.getByText(/Aparna · Voice Reception Desk/i)).toBeTruthy();
    expect(screen.getByText('Andheri West')).toBeTruthy();
    expect(screen.getByText(new RegExp(`Talk to ${BRAND_CONFIG.name}`, 'i'))).toBeTruthy();

    const firstPrompt = BRAND_CONFIG.demoBusiness.samplePrompts[0];
    fireEvent.click(screen.getByText(new RegExp(firstPrompt.slice(0, 24))));
    const input = screen.getByLabelText(/Text Fallback/i) as HTMLInputElement;
    expect(input.value).toBe(firstPrompt);
  });

  it('renders interactive WelcomePage stage explorer and autonomy simulator', () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue({
      ok: true,
      json: async () => ({
        mode: 'live',
        voice_pipeline_ready: true,
        missing_voice_keys: [],
        brand: {
          name: BRAND_CONFIG.name,
          tagline: BRAND_CONFIG.tagline,
          demo_business_name: BRAND_CONFIG.demoBusiness.name,
          timezone: BRAND_CONFIG.demoBusiness.timezone,
        },
        providers: {},
      }),
    } as Response);

    render(
      <MemoryRouter>
        <WelcomePage />
      </MemoryRouter>
    );

    expect(screen.getByText(BRAND_CONFIG.tagline)).toBeTruthy();

    // Stage switcher: click Auto-Dispatch tab
    fireEvent.click(screen.getByRole('tab', { name: /Auto-Dispatch/i }));
    expect(screen.getByText('Vikram Kamble')).toBeTruthy();

    // Stage switcher: click Smart Escalation tab
    fireEvent.click(screen.getByRole('tab', { name: /Smart Escalation/i }));
    expect(screen.getByText(/Out-of-Area or Emergency Escalation/i)).toBeTruthy();

    // Autonomy Mode simulator: switch to Conservative
    fireEvent.click(screen.getByRole('button', { name: /^Conservative$/i }));
    expect(
      screen.getByText(/Slot held tentatively — awaits owner tap to confirm & assign\./i)
    ).toBeTruthy();
  });
});
