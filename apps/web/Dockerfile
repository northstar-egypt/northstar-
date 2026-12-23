# NorthStar web image for local development, on Node 22 (Node 20 reached end of life in April 2026).
# Runs the Next.js dev server. A multi-stage production build comes later (TODO).
FROM node:22-slim

WORKDIR /app

# Security updates for the base image's own packages, and npm 11.21.3 in place of the npm 10 that
# ships with Node 22, whose bundled packages have more known advisories. npm is pinned exactly so
# the image cannot change without a commit. The image scan in
# .github/workflows/security.yml checks both; see "Dependency and image scanning" in
# docs/threat-model.md.
RUN apt-get update && apt-get upgrade -y && rm -rf /var/lib/apt/lists/* \
    && npm install -g npm@11.21.3

# Install dependencies first for layer caching. In local dev docker-compose also mounts the
# source over this, but baking deps in keeps a cold `docker compose up` working on its own.
COPY package.json ./
RUN npm install

COPY . .

EXPOSE 3000

CMD ["npm", "run", "dev"]
