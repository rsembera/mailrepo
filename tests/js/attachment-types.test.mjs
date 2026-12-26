import test from 'node:test';
import assert from 'node:assert/strict';
import { isViewableInBrowser, nameForOpening } from '../../web/static/js/attachment-types.js';

test('the extension decides, not the type the sender declared', () => {
    assert.equal(isViewableInBrowser('application/pdf', 'Statement.terminal'), false);
    assert.equal(isViewableInBrowser('image/png', 'x.png.command'), false);
    assert.equal(isViewableInBrowser('application/pdf', 'x.pdf.'), false);
});

test('ordinary attachments are still offered', () => {
    assert.equal(isViewableInBrowser('application/octet-stream', 'Invoice.PDF'), true);
    assert.equal(isViewableInBrowser('text/plain; charset=utf-8', 'notes.txt'), true);
    assert.equal(isViewableInBrowser('application/pdf', 'scan'), true);
    assert.equal(isViewableInBrowser('application/zip', 'scan'), false);
});

test('a file with no extension is opened under the one its type implies', () => {
    assert.equal(nameForOpening('scan', 'application/pdf'), 'scan.pdf');
    assert.equal(nameForOpening('run.terminal', 'application/pdf'), 'run.terminal');
    assert.equal(nameForOpening('', 'image/png'), 'file.png');
});
