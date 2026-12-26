/**
 * Take nested frames and connection hints out of an email's HTML.
 *
 * The viewer's policy blocks what they would load, but Chrome opens a
 * connection to the named host before it applies the policy, which tells
 * the sender when the mail was read and from where. No email needs them.
 *
 * Parsed with DOMParser, which is inert: nothing loads and nothing runs.
 * An email without any of these tags is returned untouched, so ordinary
 * mail is never re-serialised.
 */
const SUSPECT = /<(?:iframe|frame|frameset|object|embed|portal|link)\b/i;
const HINTS = ['preconnect', 'dns-prefetch', 'prefetch', 'preload', 'modulepreload', 'prerender'];

export function withoutNestedFrames(html) {
    if (!html || !SUSPECT.test(html)) return html;
    const doc = new DOMParser().parseFromString(html, 'text/html');
    // A <frameset> replaces <body>; there is no message in one.
    doc.querySelectorAll('iframe, frame, frameset, object, embed, portal').forEach(el => el.remove());
    doc.querySelectorAll('link').forEach(el => {
        const rels = (el.getAttribute('rel') || '').toLowerCase().split(/\s+/);
        if (rels.some(rel => HINTS.includes(rel))) el.remove();
    });
    return doc.documentElement.outerHTML;
}
