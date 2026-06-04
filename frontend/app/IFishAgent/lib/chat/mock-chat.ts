export function createId(prefix: string) {
  return `${prefix}-${crypto.randomUUID()}`;
}

export function deriveConversationTitle(message: string) {
  const normalized = message.trim().replace(/\s+/g, " ");
  return normalized.slice(0, 18) || "新聊天";
}

export function buildMockAnswer(message: string) {
  return [
    "我已经收到你的问题，当前页面先使用本地流式模拟，后续可以直接替换成后端 SSE 输出。",
    "",
    "### 你的问题",
    `- ${message}`,
    "",
    "### 当前前端能力",
    "- 左侧边栏固定了新聊天和历史聊天入口",
    "- 中间区域支持滚动显示历史会话",
    "- 右侧消息区域支持 Markdown 渲染与代码块复制",
    "- 回复采用逐字追加的方式模拟流式输出",
    "",
    "```ts",
    "const streamState = {",
    '  mode: "mock-sse",',
    '  readyForBackend: true,',
    "};",
    "```",
  ].join("\n");
}
