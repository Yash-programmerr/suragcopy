FROM node:22-alpine AS builder
WORKDIR /app
COPY package.json package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci --fetch-retries=8 --fetch-timeout=180000 --loglevel=warn
COPY . .
ARG SURAG_API_UPSTREAM=http://api:8000
ENV SURAG_API_UPSTREAM=${SURAG_API_UPSTREAM} NEXT_TELEMETRY_DISABLED=1
RUN --mount=type=cache,target=/root/.cache/next-swc npm run build

FROM node:22-alpine
WORKDIR /app
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 SURAG_API_UPSTREAM=http://api:8000
COPY --from=builder /app/package.json ./
COPY --from=builder /app/node_modules ./node_modules
COPY --from=builder /app/.next ./.next
COPY --from=builder /app/public ./public
COPY --from=builder /app/next.config.mjs ./
EXPOSE 3000
CMD ["npm", "run", "start"]
