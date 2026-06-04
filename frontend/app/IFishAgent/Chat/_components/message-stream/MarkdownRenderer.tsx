"use client";

import { Check, Copy } from "lucide-react";
import { isValidElement, useMemo, useState } from "react";
import type { ComponentPropsWithoutRef } from "react";
import type { Components } from "react-markdown";
import ReactMarkdown from "react-markdown";
import rehypeHighlight from "rehype-highlight";
import remarkGfm from "remark-gfm";

type MarkdownRendererProps = {
  content: string;
};

type CodeBlockProps = {
  className?: string;
  children: React.ReactNode;
};

type MarkdownCodeProps = ComponentPropsWithoutRef<"code"> & {
  inline?: boolean;
};

const simpleLabelPattern = /^[A-Za-z][A-Za-z0-9_./(),;:+\- ]{1,80}$/;
const identifierPattern = /^[A-Za-z][A-Za-z0-9_./();:+\-]{0,80}$/;
const markdownListPattern = /^([-+*]|\d+[.)])\s+/;

function normalizeSimpleLabel(text: string) {
  return text.normalize("NFKC").replace(/[‐‑‒–—―−]/g, "-").trim();
}

function extractTextContent(node: React.ReactNode): string {
  if (typeof node === "string" || typeof node === "number") {
    return String(node);
  }

  if (Array.isArray(node)) {
    return node.map(extractTextContent).join("");
  }

  if (isValidElement<{ children?: React.ReactNode }>(node)) {
    return extractTextContent(node.props.children);
  }

  return "";
}

function promoteIndentedCodeBlocks(content: string) {
  const lines = content.split("\n");
  const normalizedLines: string[] = [];

  let index = 0;
  let lastNonEmptyLine = "";

  while (index < lines.length) {
    const line = lines[index];
    const isIndented = /^( {4,}|\t+)/.test(line);
    const canPromote = /[:：]$/.test(lastNonEmptyLine.trim());

    if (!isIndented || !canPromote) {
      normalizedLines.push(line);
      if (line.trim()) {
        lastNonEmptyLine = line;
      }
      index += 1;
      continue;
    }

    const block: string[] = [];
    let cursor = index;

    while (cursor < lines.length) {
      const currentLine = lines[cursor];

      if (!currentLine.trim()) {
        block.push(currentLine);
        cursor += 1;
        continue;
      }

      if (!/^( {4,}|\t+)/.test(currentLine)) {
        break;
      }

      block.push(currentLine);
      cursor += 1;
    }

    const nonEmptyBlockLines = block.filter((item) => item.trim());
    const isMarkdownListBlock =
      nonEmptyBlockLines.length > 0 && nonEmptyBlockLines.every((item) => markdownListPattern.test(item.trimStart()));

    if (nonEmptyBlockLines.length === 1) {
      const singleLine = nonEmptyBlockLines[0].trim();

      normalizedLines.push(simpleLabelPattern.test(singleLine) ? `**${singleLine}**` : singleLine);
      lastNonEmptyLine = singleLine;
      index = cursor;
      continue;
    }

    if (isMarkdownListBlock) {
      const commonIndent = Math.min(
        ...nonEmptyBlockLines.map((item) => {
          const match = item.match(/^( +|\t+)/)?.[0] ?? "";
          return match.replace(/\t/g, "  ").length;
        }),
      );

      normalizedLines.push(
        ...block.map((item) => {
          if (!item.trim()) {
            return "";
          }

          return item.startsWith("\t") ? item.replace(/^\t/, "") : item.slice(commonIndent);
        }),
      );

      const lastBlockLine = [...block].reverse().find((item) => item.trim());
      if (lastBlockLine) {
        lastNonEmptyLine = lastBlockLine.trim();
      }
      index = cursor;
      continue;
    }

    if (nonEmptyBlockLines.length < 2) {
      normalizedLines.push(...block);
      const lastBlockLine = [...block].reverse().find((item) => item.trim());
      if (lastBlockLine) {
        lastNonEmptyLine = lastBlockLine;
      }
      index = cursor;
      continue;
    }

    const commonIndent = Math.min(
      ...nonEmptyBlockLines.map((item) => {
        const match = item.match(/^( +|\t+)/)?.[0] ?? "";
        return match.replace(/\t/g, "  ").length;
      }),
    );

    normalizedLines.push("```");
    normalizedLines.push(
      ...block.map((item) => {
        if (!item.trim()) {
          return "";
        }

        return item.startsWith("\t") ? item.replace(/^\t/, "") : item.slice(commonIndent);
      }),
    );
    normalizedLines.push("```");

    const lastBlockLine = [...block].reverse().find((item) => item.trim());
    if (lastBlockLine) {
      lastNonEmptyLine = lastBlockLine;
    }
    index = cursor;
  }

  return normalizedLines.join("\n");
}

function normalizeSimpleCodeLabels(content: string) {
  return content
    .replace(/```(?:[\w-]+)?\n([\s\S]*?)```/g, (match, blockContent: string) => {
      const lines = blockContent
        .split("\n")
        .map((line) => normalizeSimpleLabel(line))
        .filter(Boolean);

      if (lines.length === 1 && simpleLabelPattern.test(lines[0])) {
        return `**${lines[0]}**`;
      }

      return match;
    })
    .replace(
      /^(?: {4,}|\t+)([A-Za-z][A-Za-z0-9_./(),;:+\- ]{1,80})\s*$/gm,
      (_, label: string) => `**${normalizeSimpleLabel(label)}**`,
    );
}

function normalizeMarkdownContent(content: string) {
  let normalized = content.replace(/\r\n?/g, "\n");

  if (!normalized.includes("\n") && normalized.includes("\\n")) {
    normalized = normalized.replace(/\\n/g, "\n");
  }

  normalized = normalizeSimpleCodeLabels(normalized);

  if (!normalized.includes("```")) {
    normalized = promoteIndentedCodeBlocks(normalized);
  }

  return normalized;
}

function shouldRenderInlineAsStrong(text: string) {
  const normalized = normalizeSimpleLabel(text);

  if (!normalized || normalized.includes("\n")) {
    return false;
  }

  if (!identifierPattern.test(normalized)) {
    return false;
  }

  return /[/:;+]|\b[A-Z0-9-]{3,}\b|-\/-/.test(normalized);
}

function CodeBlock({ className, children }: CodeBlockProps) {
  const [copied, setCopied] = useState(false);
  const code = useMemo(() => extractTextContent(children).replace(/\n$/, ""), [children]);
  const lang = className?.replace(/^language-/, "") ?? "";

  async function handleCopy() {
    await navigator.clipboard.writeText(code);
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1400);
  }

  return (
    <div className="group/code relative my-3 overflow-hidden rounded-xl border border-black/[0.07] bg-[#f9f9f9]">
      <div className="flex items-center justify-between border-b border-black/[0.06] px-3.5 py-1.5">
        <span className="font-mono text-[12px] text-black/35">{lang}</span>
        <button
          type="button"
          onClick={handleCopy}
          aria-label={copied ? "已复制代码" : "复制代码"}
          className="inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-[12px] text-black/40 transition hover:bg-black/[0.06] hover:text-black/70"
        >
          {copied ? <Check className="h-3 w-3 text-emerald-600" /> : <Copy className="h-3 w-3" />}
          <span>{copied ? "已复制" : "复制"}</span>
        </button>
      </div>
      <pre className="overflow-x-auto px-4 py-3 leading-[1.75]">
        <code className={className}>{children}</code>
      </pre>
    </div>
  );
}

export function MarkdownRenderer({ content }: MarkdownRendererProps) {
  const normalizedContent = useMemo(() => normalizeMarkdownContent(content), [content]);
  const components = useMemo<Components>(
    () => ({
      table({ children, ...props }) {
        return (
          <div className="my-3 overflow-x-auto rounded-lg border border-black/[0.08]">
            <table className="w-full border-collapse" {...props}>
              {children}
            </table>
          </div>
        );
      },
      thead({ children, ...props }) {
        return (
          <thead className="bg-[#f7f7f7]" {...props}>
            {children}
          </thead>
        );
      },
      th({ children, ...props }) {
        return (
          <th
            className="border-b border-black/[0.08] px-3.5 py-2 text-left font-medium text-black/50"
            {...props}
          >
            {children}
          </th>
        );
      },
      td({ children, ...props }) {
        return (
          <td
            className="border-b border-black/[0.05] px-3.5 py-2 text-black/75 last:border-b-0 first:font-bold"
            {...props}
          >
            {children}
          </td>
        );
      },
      h1({ children, ...props }) {
        return (
          <h1 className="mb-3 mt-5 font-medium leading-tight text-black/90 first:mt-0" {...props}>
            {children}
          </h1>
        );
      },
      h2({ children, ...props }) {
        return (
          <h2 className="mb-2 mt-4 font-medium leading-snug text-black/85 first:mt-0" {...props}>
            {children}
          </h2>
        );
      },
      h3({ children, ...props }) {
        return (
          <h3 className="mb-2 mt-3 font-medium leading-snug text-black/80 first:mt-0" {...props}>
            {children}
          </h3>
        );
      },
      h4({ children, ...props }) {
        return (
          <h4 className="mb-1.5 mt-3 font-medium text-black/65 first:mt-0" {...props}>
            {children}
          </h4>
        );
      },
      p({ children, ...props }) {
        return (
          <p className="mb-2.5 leading-[1.8] text-black/82 last:mb-0" {...props}>
            {children}
          </p>
        );
      },
      ul({ children, ...props }) {
        return (
          <ul
            className="my-2.5 flex flex-col gap-1 pl-5 leading-[1.8] text-black/82 [&_ul]:mb-0 [&_ul]:mt-1"
            {...props}
          >
            {children}
          </ul>
        );
      },
      ol({ children, ...props }) {
        return (
          <ol
            className="my-2.5 flex list-decimal flex-col gap-1 pl-5 leading-[1.8] text-black/82 [&_ol]:mb-0 [&_ol]:mt-1"
            {...props}
          >
            {children}
          </ol>
        );
      },
      li({ children, ...props }) {
        return (
          <li className="marker:text-black/35" {...props}>
            {children}
          </li>
        );
      },
      blockquote({ children, ...props }) {
        return (
          <blockquote
            className="my-3 border-l-2 border-black/15 pl-3.5 italic text-black/55"
            {...props}
          >
            {children}
          </blockquote>
        );
      },
      hr() {
        return <hr className="my-4 border-t border-black/[0.08]" />;
      },
      strong({ children, ...props }) {
        return (
          <strong className="font-medium text-black/90" {...props}>
            {children}
          </strong>
        );
      },
      em({ children, ...props }) {
        return (
          <em className="italic text-black/75" {...props}>
            {children}
          </em>
        );
      },
      a({ children, href, ...props }) {
        return (
          <a
            href={href}
            className="text-[#2563eb] no-underline hover:underline"
            target="_blank"
            rel="noopener noreferrer"
            {...props}
          >
            {children}
          </a>
        );
      },
      code(props) {
        const { className, children, inline } = props as MarkdownCodeProps;
        const codeText = normalizeSimpleLabel(extractTextContent(children));

        if (inline) {
          if (shouldRenderInlineAsStrong(codeText)) {
            return <strong>{codeText}</strong>;
          }

          return (
            <code className="rounded-[4px] bg-[#f0f0f0] px-[5px] py-[2px] font-mono text-[0.9em] text-violet-700">
              {children}
            </code>
          );
        }

        if (codeText && simpleLabelPattern.test(codeText) && !codeText.includes("\n")) {
          return <strong>{codeText}</strong>;
        }

        return <CodeBlock className={className}>{children}</CodeBlock>;
      },
    }),
    [],
  );

  return (
    <div className="prose-chat">
      <ReactMarkdown remarkPlugins={[remarkGfm]} rehypePlugins={[rehypeHighlight]} components={components}>
        {normalizedContent}
      </ReactMarkdown>
    </div>
  );
}
