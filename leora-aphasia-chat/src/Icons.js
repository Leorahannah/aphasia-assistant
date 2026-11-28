import React from "react";

// Simple line icons (24px grid, 2px stroke). Decorative by default; pass a label when an
// icon is the only content of a control.
const Svg = ({ children, size = 20, label, ...rest }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"
       strokeLinecap="round" strokeLinejoin="round" aria-hidden={label ? undefined : true}
       role={label ? "img" : undefined} aria-label={label} {...rest}>
    {children}
  </svg>
);

export const IconChat = (p) => (
  <Svg {...p}><path d="M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12z" /></Svg>
);
export const IconHome = (p) => (
  <Svg {...p}><path d="M3 10.5 12 3l9 7.5" /><path d="M5 9.5V20h14V9.5" /><path d="M10 20v-6h4v6" /></Svg>
);
export const IconWorld = (p) => (
  <Svg {...p}><circle cx="12" cy="12" r="2.5" /><circle cx="5" cy="6" r="2" /><circle cx="19" cy="6" r="2" />
    <circle cx="5" cy="18" r="2" /><circle cx="19" cy="18" r="2" />
    <path d="M6.6 7.3 10 10.3M17.4 7.3 14 10.3M6.6 16.7 10 13.7M17.4 16.7 14 13.7" /></Svg>
);
export const IconMic = (p) => (
  <Svg {...p}><rect x="9" y="3" width="6" height="11" rx="3" /><path d="M5 11a7 7 0 0 0 14 0M12 18v3" /></Svg>
);
export const IconStop = (p) => (
  <Svg {...p}><rect x="6" y="6" width="12" height="12" rx="2" fill="currentColor" /></Svg>
);
export const IconSend = (p) => (
  <Svg {...p}><path d="M5 12h13M13 6l6 6-6 6" /></Svg>
);
export const IconWrite = (p) => (
  <Svg {...p}><path d="M4 20h4L19 9a2.8 2.8 0 0 0-4-4L4 16v4z" /><path d="M13.5 6.5l4 4" /></Svg>
);
export const IconSpeaker = (p) => (
  <Svg {...p}><path d="M4 9v6h4l5 4V5L8 9H4z" /><path d="M16.5 8.5a5 5 0 0 1 0 7M19 6a8.5 8.5 0 0 1 0 12" /></Svg>
);
export const IconLock = (p) => (
  <Svg {...p}><rect x="5" y="11" width="14" height="9" rx="2" /><path d="M8 11V8a4 4 0 0 1 8 0v3" /></Svg>
);
export const IconUpload = (p) => (
  <Svg {...p}><path d="M12 15V4M7 9l5-5 5 5" /><path d="M4 15v4a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-4" /></Svg>
);
export const IconRefresh = (p) => (
  <Svg {...p}><path d="M20 11a8 8 0 0 0-14.5-4.5L4 8M4 4v4h4M4 13a8 8 0 0 0 14.5 4.5L20 16M20 20v-4h-4" /></Svg>
);
export const IconText = (p) => (
  <Svg {...p}><path d="M4 19 9 5l5 14M5.8 14h6.4M15 19l3-8 3 8M15.9 16.5h4.2" /></Svg>
);
export const IconSimplify = (p) => (
  <Svg {...p}><path d="M4 6h16M4 12h10M4 18h6" /></Svg>
);
