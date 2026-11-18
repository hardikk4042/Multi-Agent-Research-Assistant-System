// Markdown renderer (lightweight, no external deps)
export function renderMarkdown(md) {
  if (!md) return '';

  let html = md
    // Headings
    .replace(/^### (.+)$/gm, '<h3>$1</h3>')
    .replace(/^## (.+)$/gm, '<h2>$1</h2>')
    .replace(/^# (.+)$/gm, '<h1>$1</h1>')
    // Bold
    .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
    // Italic
    .replace(/\*(.+?)\*/g, '<em>$1</em>')
    // Inline code
    .replace(/`([^`]+)`/g, '<code>$1</code>')
    // Links
    .replace(/\[(.+?)\]\((.+?)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>')
    // Unordered list items
    .replace(/^[-*] (.+)$/gm, '<li>$1</li>')
    // Ordered list items
    .replace(/^\d+\. (.+)$/gm, '<li>$1</li>')
    // Horizontal rule
    .replace(/^---$/gm, '<hr />')
    // Paragraphs (double newline)
    .replace(/\n\n/g, '</p><p>')
    // Wrap in p tags
    .replace(/^(?!<[h|li|hr])(.+)$/gm, (match) => {
      if (match.trim() && !match.startsWith('<')) return match;
      return match;
    });

  // Wrap consecutive <li> tags in <ul>
  html = html.replace(/(<li>[\s\S]+?<\/li>)+/g, (match) => `<ul>${match}</ul>`);

  return `<p>${html}</p>`;
}

export function formatDate(iso) {
  if (!iso) return '';
  return new Date(iso).toLocaleString(undefined, {
    month: 'short', day: 'numeric',
    hour: '2-digit', minute: '2-digit',
  });
}

export function getStatusColor(status) {
  switch (status) {
    case 'completed': return 'var(--accent-success)';
    case 'running': return 'var(--accent-primary)';
    case 'failed': return 'var(--accent-danger)';
    default: return 'var(--text-muted)';
  }
}
