import { render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import FormattedContent from '../components/FormattedContent';
import AiAssistantPage from '../pages/AiAssistantPage';

describe('AI Response Formatting & Security', () => {
  it('renders clean Markdown headings, lists, tables, and code blocks while blocking unsafe HTML and scripts', () => {
    const sample = [
      '## Resume Tips 🚀',
      '',
      'Keep your **summary** clear.<br>Use <b>strong action verbs</b>.',
      '---',
      '- Bullet one with `inline_code`',
      '- Bullet two',
      '',
      '1. Step one',
      '2. Step two',
      '',
      '| Section | Goal |',
      '| --- | --- |',
      '| Skills | Match role |',
      '',
      '```python',
      'def greet():',
      '    return "hello"',
      '```',
      '',
      '<script>window.__xss = true;</script>',
      '<img src="x" onerror="alert(1)" />',
      '[Click here](javascript:alert(1)) and [Safe Docs](https://example.com/guide)',
    ].join('\n');

    const { container } = render(<FormattedContent text={sample} />);

    expect(screen.getByRole('heading', { name: 'Resume Tips' })).toBeInTheDocument();
    expect(screen.getByText('summary', { selector: 'strong' })).toBeInTheDocument();
    expect(screen.getByText('inline_code', { selector: 'code' })).toBeInTheDocument();
    expect(screen.getByText('Step one')).toBeInTheDocument();
    expect(screen.getByRole('table')).toBeInTheDocument();
    expect(screen.getByText('Skills')).toBeInTheDocument();
    expect(screen.getByText(/def greet\(\):/)).toBeInTheDocument();

    // No raw Markdown markers or decorative separators remain visible
    expect(container.textContent).not.toContain('## ');
    expect(container.textContent).not.toContain('**');
    expect(container.textContent).not.toContain('🚀');
    expect(container.textContent).not.toContain('<br>');
    expect(container.textContent).not.toContain('<b>');

    // No unsafe script, img, or javascript: links exist in DOM
    expect(container.querySelector('script')).toBeNull();
    expect(container.querySelector('img')).toBeNull();
    expect(window.__xss).toBeUndefined();

    const links = container.querySelectorAll('a');
    expect(links).toHaveLength(1);
    expect(links[0].getAttribute('href')).toBe('https://example.com/guide');
  });

  it('deduplicates assistant citations and labels retrieval similarity clearly', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => [
        {
          id: 101,
          role: 'assistant',
          message: '### Interview Plan\n\n- Practice **STAR** stories.',
          citations: [
            { source_name: 'interview_and_dsa_guide.txt', category: 'interview_resources', similarity: 0.62 },
            { source_name: 'interview_and_dsa_guide.txt', category: 'interview_resources', similarity: 0.84 },
            { source_name: 'resume_and_ats_guide.txt', category: 'resume_guidelines', similarity: 0.71 },
          ],
          model_used: 'openai/gpt-oss-120b',
          created_at: '2026-12-07T10:00:00Z',
        },
      ],
    });

    render(
      <MemoryRouter>
        <AiAssistantPage />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'Interview Plan' })).toBeInTheDocument();
    });

    expect(screen.getByText(/chunk similarity, not answer confidence/i)).toBeInTheDocument();
    expect(screen.getByText(/interview_and_dsa_guide\.txt · 84% retrieval similarity/i)).toBeInTheDocument();
    expect(screen.queryByText(/62% retrieval similarity/i)).toBeNull();
    expect(screen.getByText(/resume_and_ats_guide\.txt · 71% retrieval similarity/i)).toBeInTheDocument();
  });
});
