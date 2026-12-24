import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';

interface MarkdownMessageProps {
  content: string;
}

export function MarkdownMessage({ content }: MarkdownMessageProps) {
  return (
    <div className="max-w-none text-[14px] leading-7 text-slate-700">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          h2: ({ children }) => (
            <h2 className="mb-2 mt-4 text-[15px] font-semibold tracking-tight text-slate-900 first:mt-0">
              {children}
            </h2>
          ),
          h3: ({ children }) => (
            <h3 className="mb-1.5 mt-3.5 flex items-center gap-2 text-[14px] font-semibold tracking-tight text-slate-900 first:mt-0">
              <span className="inline-block h-3.5 w-1 rounded-full bg-[#1E40AF]" />
              <span>{children}</span>
            </h3>
          ),
          h4: ({ children }) => (
            <h4 className="mb-1 mt-3 text-[13px] font-semibold text-slate-800">{children}</h4>
          ),
          p: ({ children }) => <p className="my-2 leading-7 text-slate-700 first:mt-0 last:mb-0">{children}</p>,
          ul: ({ children }) => <ul className="my-2 list-disc space-y-1.5 pl-5 marker:text-slate-400">{children}</ul>,
          ol: ({ children }) => (
            <ol className="my-2 list-decimal space-y-1.5 pl-5 marker:font-medium marker:text-slate-500">
              {children}
            </ol>
          ),
          li: ({ children }) => <li className="leading-relaxed text-slate-700">{children}</li>,
          strong: ({ children }) => (
            <strong className="font-semibold text-slate-900">{children}</strong>
          ),
          blockquote: ({ children }) => (
            <blockquote className="my-3 rounded-r-lg border-l-[3px] border-[#1E40AF]/60 bg-blue-50/50 px-3.5 py-2 text-[13px] text-slate-600">
              {children}
            </blockquote>
          ),
          hr: () => <hr className="my-4 border-slate-200/80" />,
          code: ({ children }) => (
            <code className="park-num rounded-md border border-slate-200/80 bg-slate-100/90 px-1.5 py-0.5 font-mono text-[12px] font-medium text-[#1E3A8A]">
              {children}
            </code>
          ),
          table: ({ children }) => (
            <div className="my-3 overflow-x-auto rounded-xl border border-slate-200/90 bg-white shadow-[0_1px_2px_rgba(15,23,42,0.03)]">
              <table className="w-full border-collapse text-left text-[12.5px]">{children}</table>
            </div>
          ),
          thead: ({ children }) => (
            <thead className="border-b border-slate-200/90 bg-slate-50/90">{children}</thead>
          ),
          th: ({ children }) => (
            <th className="px-3.5 py-2 font-semibold text-slate-700">{children}</th>
          ),
          td: ({ children }) => (
            <td className="park-num border-t border-slate-100 px-3.5 py-2 text-slate-700">
              {children}
            </td>
          ),
        }}
      >
        {content}
      </ReactMarkdown>
    </div>
  );
}
