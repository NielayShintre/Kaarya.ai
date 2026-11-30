import plumberSvg from '../assets/illustrations/characters/plumber.svg';
import businessOwnerSvg from '../assets/illustrations/characters/business-owner.svg';
import customerSvg from '../assets/illustrations/characters/customer.svg';
import receptionistSvg from '../assets/illustrations/characters/receptionist.svg';
import voiceBookingSvg from '../assets/illustrations/scenes/voice-booking.svg';
import jobAssignmentSvg from '../assets/illustrations/scenes/job-assignment.svg';
import bookingSuccessSvg from '../assets/illustrations/scenes/booking-success.svg';
import emptyScheduleSvg from '../assets/illustrations/scenes/empty-schedule.svg';
import attentionRequiredSvg from '../assets/illustrations/scenes/attention-required.svg';
import listeningSvg from '../assets/illustrations/animations/listening.svg';
import processingSvg from '../assets/illustrations/animations/processing.svg';
import bookingConfirmedSvg from '../assets/illustrations/animations/booking-confirmed.svg';

export type IllustrationKey =
  | 'plumber'
  | 'businessOwner'
  | 'customer'
  | 'receptionist'
  | 'voiceBooking'
  | 'jobAssignment'
  | 'bookingSuccess'
  | 'emptySchedule'
  | 'attentionRequired'
  | 'listening'
  | 'processing'
  | 'bookingConfirmed';

export interface IllustrationAsset {
  src: string;
  defaultAlt: string;
}

export const ILLUSTRATIONS: Record<IllustrationKey, IllustrationAsset> = {
  plumber: {
    src: plumberSvg,
    defaultAlt: 'Plumbing technician avatar',
  },
  businessOwner: {
    src: businessOwnerSvg,
    defaultAlt: 'Service business owner avatar',
  },
  customer: {
    src: customerSvg,
    defaultAlt: 'Customer avatar',
  },
  receptionist: {
    src: receptionistSvg,
    defaultAlt: 'Aparna, AI operations receptionist avatar',
  },
  voiceBooking: {
    src: voiceBookingSvg,
    defaultAlt: 'Plumber and voice booking smartphone illustration',
  },
  jobAssignment: {
    src: jobAssignmentSvg,
    defaultAlt: 'Business owner assigning a plumbing job to technician',
  },
  bookingSuccess: {
    src: bookingSuccessSvg,
    defaultAlt: 'Customer with confirmed plumbing appointment badge',
  },
  emptySchedule: {
    src: emptyScheduleSvg,
    defaultAlt: 'Business owner beside an open schedule board',
  },
  attentionRequired: {
    src: attentionRequiredSvg,
    defaultAlt: 'Receptionist flagging a customer request for owner review',
  },
  listening: {
    src: listeningSvg,
    defaultAlt: 'Listening microphone pulse animation',
  },
  processing: {
    src: processingSvg,
    defaultAlt: 'Processing request dots animation',
  },
  bookingConfirmed: {
    src: bookingConfirmedSvg,
    defaultAlt: 'Booking confirmed checkmark badge',
  },
};

export interface DemoServiceItem {
  name: string;
  durationMinutes: number;
}

export interface BrandConfig {
  name: string;
  tagline: string;
  logoPath: string;
  demoBusiness: {
    name: string;
    city: string;
    timezone: string;
    operatingHours: string;
    coveredAreas: string[];
    services: DemoServiceItem[];
    samplePrompts: string[];
    openingGreeting: string;
    fictionalNotice: string;
  };
  colors: {
    cream: string;
    charcoal: string;
    terracotta: string;
    terracottaDark: string;
    sage: string;
    sageDark: string;
    sand: string;
    lavender: string;
  };
  typography: {
    latin: string;
    devanagari: string;
  };
  illustrations: {
    style: string;
    basePath: string;
  };
}

export const BRAND_CONFIG: BrandConfig = {
  name: 'Kaarya.ai',
  tagline: 'Every request, in good hands.',
  logoPath: '/kaarya-mark.svg',
  demoBusiness: {
    name: 'Shree Plumbing Services',
    city: 'Mumbai, India',
    timezone: 'Asia/Kolkata',
    operatingHours: 'Daily 9:00 AM – 7:00 PM IST',
    coveredAreas: [
      'Andheri West',
      'Andheri East',
      'Bandra West',
      'Juhu',
      'Goregaon West',
    ],
    services: [
      { name: 'Pipe leakage repair', durationMinutes: 60 },
      { name: 'Tap installation or replacement', durationMinutes: 45 },
      { name: 'Drain blockage', durationMinutes: 60 },
      { name: 'Water pump repair', durationMinutes: 90 },
      { name: 'Bathroom fittings installation', durationMinutes: 90 },
    ],
    samplePrompts: [
      'Mere bathroom ka pipe leak ho raha hai Andheri West mein.',
      'Kitchen ka tap badalna hai, Bandra West mein aaj slot milega?',
      'Juhu mein sink ka drain block ho gaya hai, bahut paani bhar raha hai.',
    ],
    openingGreeting:
      'Namaste! Shree Plumbing Services mein aapka swagat hai. Bataiye, plumbing mein kya problem aa rahi hai?',
    fictionalNotice:
      'Demo business, technicians, customers, and sample records shown here are fictional.',
  },
  colors: {
    cream: '#F8F6F1',
    charcoal: '#272824',
    terracotta: '#C47B53',
    terracottaDark: '#A55F39',
    sage: '#A5B59A',
    sageDark: '#4E6143',
    sand: '#EAE1D4',
    lavender: '#88769C',
  },
  typography: {
    latin: 'Inter',
    devanagari: 'Noto Sans Devanagari',
  },
  illustrations: {
    style: 'Warm Colored Hand-Drawn Ink (Open Peeps CC0 + brand scenes)',
    basePath: '/src/assets/illustrations',
  },
};
