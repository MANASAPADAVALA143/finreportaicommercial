import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { InfoRow } from './parts';

describe('InfoRow', () => {
  it('shows a value given either way', () => {
    expect(renderToStaticMarkup(<InfoRow label="Tax code" value="VAT5" />)).toContain('VAT5');
    expect(renderToStaticMarkup(<InfoRow label="Tax code">VAT5</InfoRow>)).toContain('VAT5');
  });
});
