import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { Check, Copy } from 'lucide-react';
import { BRAND_CONFIG } from '../config/brand';
import { Button, Card, ConfirmationScreen, EmptyState, Illustration } from '../components';
import type { PublicBookingResponse } from '../types/api';

function formatBookingWindow(startIso: string, endIso: string): string {
  try {
    const start = new Date(startIso);
    const end = new Date(endIso);
    const dateStr = new Intl.DateTimeFormat('en-IN', {
      timeZone: 'Asia/Kolkata',
      day: 'numeric',
      month: 'short',
      year: 'numeric',
    }).format(start);
    const timeFmt = new Intl.DateTimeFormat('en-IN', {
      timeZone: 'Asia/Kolkata',
      hour: 'numeric',
      minute: '2-digit',
    });
    return `${dateStr} · ${timeFmt.format(start)} – ${timeFmt.format(end)} IST`;
  } catch {
    return startIso;
  }
}

export function PublicBookingPage() {
  const { token } = useParams<{ token: string }>();
  const [booking, setBooking] = useState<PublicBookingResponse | null>(null);
  const [loading, setLoading] = useState(Boolean(token));
  const [error, setError] = useState<string | null>(token ? null : 'Missing booking token.');
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    let active = true;
    if (!token) {
      return;
    }
    fetch(`/api/booking/${encodeURIComponent(token)}`)
      .then(async (res) => {
        if (!res.ok) throw new Error(res.status === 404 ? 'Not found' : `HTTP ${res.status}`);
        return (await res.json()) as PublicBookingResponse;
      })
      .then((data) => {
        if (active) setBooking(data);
      })
      .catch((err) => {
        if (active) setError(err instanceof Error ? err.message : 'Unable to load booking.');
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [token]);

  const copyLink = async () => {
    try {
      await navigator.clipboard?.writeText(window.location.href);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      // Clipboard unavailable in restricted browser context
    }
  };

  if (loading) {
    return (
      <main className="mx-auto max-w-xl px-4 py-10 sm:px-6">
        <Card className="text-center">
          <div className="mx-auto mb-3 h-24 w-24">
            <Illustration name="processing" className="h-full w-full object-contain" />
          </div>
          <p className="text-sm font-medium text-[#5F5E57]">Loading booking details…</p>
        </Card>
      </main>
    );
  }

  if (error || !booking) {
    return (
      <main className="mx-auto max-w-xl px-4 py-10 sm:px-6">
        <EmptyState
          illustration="emptySchedule"
          title="Booking reference not found"
          description="This confirmation link may be invalid or expired. Book a new visit or verify the reference code."
          action={
            <Link to="/book">
              <Button variant="primary" size="md">
                Go to Booking Desk
              </Button>
            </Link>
          }
        />
      </main>
    );
  }

  return (
    <main className="mx-auto max-w-2xl px-4 py-8 sm:px-6">
      <ConfirmationScreen
        summary={{
          reference: booking.public_token,
          customerName: booking.customer_first_name || 'Customer',
          serviceName: booking.service_name,
          locality: booking.locality || BRAND_CONFIG.demoBusiness.city,
          slotLabel: formatBookingWindow(booking.scheduled_start, booking.scheduled_end),
          status: booking.status,
        }}
        technician={
          booking.technician_first_name
            ? {
                name: `${booking.technician_first_name} (Assigned Plumber)`,
                specialties: [booking.service_name],
              }
            : undefined
        }
        actions={
          <>
            <Button
              variant="secondary"
              size="md"
              icon={copied ? <Check className="h-4 w-4" /> : <Copy className="h-4 w-4" />}
              onClick={() => void copyLink()}
            >
              {copied ? 'Copied!' : 'Copy confirmation link'}
            </Button>
            <Link to="/book">
              <Button variant="primary" size="md">
                Book Another Service
              </Button>
            </Link>
          </>
        }
      />
    </main>
  );
}
