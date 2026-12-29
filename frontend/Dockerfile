# Images for the WeHire web app.
#   dev:  local docker compose (compose.yaml sets target: dev). Source is mounted; next dev reloads.
#   prod: staging and production. docker build --target prod -t wehire-frontend frontend
#         One image serves every environment: the browser calls /api on the site's own address and the
#         server forwards it to the backend. Only change the build args if your setup differs:
#           INTERNAL_API_URL               backend address inside the private network (fixed at build time)
#           NEXT_PUBLIC_ASSESSMENT_ORIGIN  separate domain for assessment links; empty = the site's address
FROM node:24-bookworm-slim AS deps
WORKDIR /workspace/frontend
ENV NEXT_TELEMETRY_DISABLED=1
COPY package.json package-lock.json ./
RUN npm ci


FROM deps AS dev
COPY . .
EXPOSE 3012
CMD ["npm", "run", "dev", "--", "--hostname", "0.0.0.0"]


FROM deps AS build
ARG INTERNAL_API_URL=http://backend:8012
ARG NEXT_PUBLIC_API_URL=/api
ARG NEXT_PUBLIC_ASSESSMENT_ORIGIN=
ENV INTERNAL_API_URL=$INTERNAL_API_URL \
    NEXT_PUBLIC_API_URL=$NEXT_PUBLIC_API_URL \
    NEXT_PUBLIC_ASSESSMENT_ORIGIN=$NEXT_PUBLIC_ASSESSMENT_ORIGIN
COPY . .
RUN npm run build


FROM node:24-bookworm-slim AS prod
# Only the standalone server and its assets; no source, no dev dependencies, non-root.
WORKDIR /app
ARG INTERNAL_API_URL=http://backend:8012
ENV NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1 \
    HOSTNAME=0.0.0.0 \
    PORT=3012 \
    INTERNAL_API_URL=$INTERNAL_API_URL
COPY --from=build --chown=node:node /workspace/frontend/.next/standalone ./
COPY --from=build --chown=node:node /workspace/frontend/.next/static ./.next/static
COPY --from=build --chown=node:node /workspace/frontend/public ./public
USER node

EXPOSE 3012
HEALTHCHECK --interval=15s --timeout=10s --start-period=30s --retries=5 \
    CMD ["node", "-e", "fetch('http://127.0.0.1:3012/sign-in').then(r => { if (!r.ok) process.exit(1); }).catch(() => process.exit(1))"]
CMD ["node", "server.js"]
