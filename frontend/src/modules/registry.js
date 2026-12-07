// One entry per FYP module. The dashboard and the module pages read from here.
// `glaze` picks the module's colour family (see tailwind.config.js).
export const MODULES = {
  bookings: {
    code: 'M1',
    path: '/bookings',
    title: 'Bookings & Events',
    owner: 'Abdullah Iftikhar Abbasi',
    glaze: 'brand',
    icon: 'calendar',
    summary: 'Take bookings, see every event on the calendar and follow each one live on the day.',
    ai: {
      name: 'Smart inquiry reader',
      text: 'Paste a WhatsApp inquiry in English or Roman Urdu and the booking form fills itself: date, venue, guests, menu and event type.',
      technique: 'NLP: entity extraction and text classification',
    },
    features: [
      'Client records and booking form (date, venue, guests, menu, package)',
      'Calendar of upcoming events, with clashes for staff and venue flagged',
      'Booking status from inquiry to confirmed, in progress and completed',
      "Live event board for everything happening today",
    ],
  },
  inventory: {
    code: 'M2',
    path: '/inventory',
    title: 'Inventory',
    owner: 'Amna Arslan',
    glaze: 'kashi',
    icon: 'box',
    summary: 'Track crockery, cutlery and equipment with QR codes as it goes out to events and comes back.',
    ai: {
      name: 'Equipment predictor',
      text: 'From guest count, menu and event type, predicts how many plates, glasses and chafing dishes to send.',
      technique: 'Machine learning: regression trained on past events',
    },
    features: [
      'Item catalogue with categories, quantities and condition',
      'Printable QR label for every item or batch',
      'Scan out to an event, scan back in, and record damage or loss',
      'Alerts for low stock and items not returned',
    ],
  },
  attendance: {
    code: 'M3',
    path: '/staff',
    title: 'Staff & Attendance',
    owner: 'Atiqa Jabeen',
    glaze: 'saffron',
    icon: 'badge',
    summary: 'Register staff faces once, then mark attendance by camera at the venue or office.',
    ai: {
      name: 'Face check-in',
      text: 'Recognises a staff member from the webcam and rejects a photo held up to the camera.',
      technique: 'Computer vision: face detection, embeddings and liveness',
    },
    features: [
      'Staff profiles with role, phone and daily wage',
      'Face registration from a few webcam photos',
      'Check-in and check-out by face, linked to the event',
      'Daily attendance sheet and absentee list',
    ],
  },
  fleet: {
    code: 'M6',
    path: '/fleet',
    title: 'Fleet & Routes',
    owner: 'Atiqa Jabeen',
    glaze: 'saffron',
    icon: 'truck',
    summary: 'See every van live on the map, send drivers their next stop and plan the day’s routes across venues.',
    ai: {
      name: 'Route planner and arrival estimates',
      text: 'Works out which van goes where and in what order so every delivery arrives inside its window, and predicts arrival times from traffic patterns.',
      technique: 'Optimisation (OR-Tools vehicle routing) and a learned travel-time model',
    },
    features: [
      'Live map of vans from the driver’s phone or a GPS tracker',
      'Driver screen with the next stop, directions and one-tap updates',
      'Arrival estimates with alerts for late vehicles and lost signal',
      'Route planner that proposes routes for a manager to approve',
    ],
  },
  concierge: {
    code: 'M4',
    path: '/concierge',
    title: 'WhatsApp Concierge',
    owner: 'Abdullah Iftikhar Abbasi',
    glaze: 'kashi',
    icon: 'phone',
    summary: 'An assistant on your WhatsApp number answers clients and hands chats to your team when needed.',
    ai: {
      name: 'Multilingual RAG concierge',
      text: 'Reads English, Urdu and Roman Urdu, answers from your own menus and terms, and collects event details for a quotation.',
      technique: 'NLP: intent classification, retrieval-augmented answers, entity extraction',
    },
    features: [
      'Replies on WhatsApp in the client’s language',
      'Answers only from your knowledge base, never guesses prices',
      'Collects event type, date and guests, then hands over for a quotation',
      'Staff inbox with take over, hand back and booking from chat',
    ],
  },
  finance: {
    code: 'M5',
    path: '/finance',
    title: 'Finance & Ledger',
    owner: 'Amna Arslan',
    glaze: 'brand',
    icon: 'wallet',
    summary: 'Record every payment in and out against an event and a person, with receipts read from photos.',
    ai: {
      name: 'Receipt reader and anomaly flags',
      text: 'Reads the total, date and supplier from a receipt photo, and flags payments and claims that look unusual for your company.',
      technique: 'OCR with a learned total ranker; Isolation Forest anomaly detection',
    },
    features: [
      'Ledger of client payments, supplier bills, wages, fuel and petty cash',
      'Expense claims from staff and drivers, approved by accounts',
      'Client balances with ready-made payment reminders',
      'Profit of each event, wages due from attendance and CSV export',
    ],
  },
}

// Full class strings so Tailwind can see them.
export const GLAZE = {
  brand: {
    tile: 'bg-brand-600 text-white',
    soft: 'bg-brand-50 text-brand-700 ring-brand-100',
    text: 'text-brand-700',
    bar: 'bg-brand-500',
    stars: 'stroke-brand-200',
  },
  kashi: {
    tile: 'bg-kashi-500 text-white',
    soft: 'bg-kashi-50 text-kashi-700 ring-kashi-100',
    text: 'text-kashi-700',
    bar: 'bg-kashi-500',
    stars: 'stroke-kashi-200',
  },
  saffron: {
    tile: 'bg-saffron-400 text-white',
    soft: 'bg-saffron-50 text-saffron-800 ring-saffron-100',
    text: 'text-saffron-700',
    bar: 'bg-saffron-400',
    stars: 'stroke-saffron-200',
  },
}
