/**
 * Put an email's HTML into a frame document, without nested frames or
 * connection hints.
 *
 * The viewer's policy blocks what those would load, but Chrome opens a
 * connection to the named host before it applies the policy, which tells
 * the sender when the mail was read and from where. No email needs them.
 *
 * Parsed with DOMParser, which is inert: nothing loads and nothing runs.
 * The parsed NODES are then moved across. They are never turned back into
 * text, because text that is parsed twice can come out different the
 * second time, and a crafted email can use that to bring a removed frame
 * back.
 */
const FRAMES = 'iframe, frame, frameset, object, embed, portal, fencedframe';
const HINTS = ['preconnect', 'dns-prefetch', 'prefetch', 'preload', 'modulepreload', 'prerender'];

function strip(root) {
    root.querySelectorAll(FRAMES).forEach(el => el.remove());
    root.querySelectorAll('link').forEach(el => {
        const rels = (el.getAttribute('rel') || '').toLowerCase().split(/\s+/);
        if (rels.some(rel => HINTS.includes(rel))) el.remove();
    });
    root.querySelectorAll('template').forEach(el => strip(el.content));
}

function copyMissingAttributes(from, to) {
    for (const { name, value } of from.attributes) {
        if (!to.hasAttribute(name)) to.setAttribute(name, value);
    }
}

/**
 * @param {Document} doc - The frame's document (sandboxed, no scripts)
 * @param {Element} root - Where in it the email goes
 * @param {string} html
 */
export function placeEmailHtml(doc, root, html) {
    // The doctype keeps the parser in the mode the frame itself is in.
    const parsed = new DOMParser().parseFromString('<!DOCTYPE html>' + (html || ''), 'text/html');
    // A <frameset> takes the place of <body>; there is no message in one.
    strip(parsed);
    for (const part of [parsed.head, parsed.body]) {
        while (part && part.firstChild) root.appendChild(part.firstChild);
    }
    // As the parser would: attributes on the email's own <html> and <body>
    // (background colour, text direction) apply to the frame's.
    copyMissingAttributes(parsed.documentElement, doc.documentElement);
    if (parsed.body) copyMissingAttributes(parsed.body, doc.body);
}
