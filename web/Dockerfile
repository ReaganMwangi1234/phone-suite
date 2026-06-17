# React + Vite dev server image (POC). For production, build and serve static assets.
FROM node:22-slim

RUN corepack enable

WORKDIR /app

COPY web/package.json ./
RUN pnpm install

COPY web/ ./

EXPOSE 5173
# --host exposes the dev server outside the container.
CMD ["pnpm", "dev", "--host", "0.0.0.0"]
