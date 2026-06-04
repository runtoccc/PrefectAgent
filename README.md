# IFishAgent

IFishAgent 是一个面向智能体产品的 monorepo 骨架仓库。

当前仓库已完成：

- 根级基础配置文件骨架
- `backend/` 目录结构与最小启动入口
- `frontend/` 目录结构与最小 App Router 页面骨架
- `plan/` 规划文档

## 目录概览

- `backend/`: FastAPI + Celery 后端骨架
- `frontend/`: Next.js App Router 前端骨架
- `docs/`: 项目文档目录
- `tools/`: MCP / OpenAPI / schema 描述目录
- `plan/`: 当前规划文档

## 当前状态

这是第一版工程骨架，重点是先把目录与入口文件搭起来，后续再逐步补充：

- 数据库配置
- 向量库接入
- 业务路由与服务层
- 前端 UI 组件与真实页面

## 启动说明

目前仅提供最小入口骨架，正式运行前还需要安装依赖并补充各自的运行配置。
