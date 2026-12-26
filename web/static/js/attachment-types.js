/**
 * Which attachments may be opened rather than saved.
 *
 * Types the server will serve inline (must match INLINE_TYPES in
 * web/responses.py) and the extensions that go with them (must match
 * OPENABLE_EXTENSIONS in launcher.py). HTML, SVG, JS, CSS and JSON are
 * deliberately absent: opened as a top-level document from the app's own
 * origin they would run with the session.
 */
const EXTENSION_FOR_TYPE = {
    'application/pdf': 'pdf',
    'text/plain': 'txt',
    'image/jpeg': 'jpg',
    'image/png': 'png',
    'image/gif': 'gif',
    'image/webp': 'webp',
};
const viewableExts = ['pdf', 'txt', 'jpg', 'jpeg', 'png', 'gif', 'webp'];

function baseType(contentType) {
    return (contentType || '').split(';')[0].trim().toLowerCase();
}

function extensionOf(filename) {
    const name = (filename || '').trim();
    return name.includes('.') ? name.split('.').pop().toLowerCase() : null;
}

/**
 * The extension decides whenever there is one: it is what the operating
 * system acts on. A "PDF" named statement.terminal is not a PDF. The
 * declared type only speaks for a file with no extension at all.
 */
export function isViewableInBrowser(contentType, filename) {
    const ext = extensionOf(filename);
    if (ext !== null) return viewableExts.includes(ext);
    return baseType(contentType) in EXTENSION_FOR_TYPE;
}

/** Give a file with no extension the one its type implies. */
export function nameForOpening(filename, contentType) {
    const name = filename || 'file';
    const implied = EXTENSION_FOR_TYPE[baseType(contentType)];
    return extensionOf(name) === null && implied ? `${name}.${implied}` : name;
}
