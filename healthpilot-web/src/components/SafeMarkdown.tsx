import Markdown, { defaultUrlTransform } from 'react-markdown';

export function SafeMarkdown({ text }: { text: string }) {
  return (
    <div className="markdown">
      <Markdown
        skipHtml
        urlTransform={defaultUrlTransform}
        components={{
          a: ({ href, children }) => (
            <a href={href} target="_blank" rel="noopener noreferrer">
              {children}
            </a>
          ),
          // Do not fetch model-supplied remote images, which can disclose browsing context.
          img: ({ alt }) => <span>[图片：{alt || '未加载'}]</span>,
        }}
      >
        {text}
      </Markdown>
    </div>
  );
}
