/** Sidebar stays open from this width; narrower uses the Threads drawer. */
export const SESSIONS_SIDEBAR_MEDIA = '(min-width: 768px)'

/** Fixed Sessions band below the app shell header (~7rem). */
export const SESSIONS_VIEWPORT_HEIGHT_CLASS = 'h-[min(720px,calc(100svh-7rem))]'

/** Transcript list: grows in the flex column and scrolls inside the pane. */
export const SESSIONS_TRANSCRIPT_SCROLLER_CLASS = 'min-h-0 flex-1 overflow-y-auto'

export function readSessionsWideLayout(): boolean {
  if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') {
    return true
  }
  return window.matchMedia(SESSIONS_SIDEBAR_MEDIA).matches
}