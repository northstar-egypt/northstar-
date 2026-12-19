# NorthStar web image for local development.
# Runs the Next.js dev server. A multi-stage production build comes later (TODO).
FROM node:20-slim

WORKDIR /app

# Security updates for the base image's own packages. The image scan in
# .github/workflows/security.yml checks them; see "Dependency and image scanning" in
# docs/threat-model.md.
RUN apt-get update && apt-get upgrade -y && rm -rf /var/lib/apt/lists/*

# Install dependencies first for layer caching. In local dev docker-compose also mounts the
# source over this, but baking deps in keeps a cold `docker compose up` working on its own.
COPY package.json ./
RUN npm install

COPY . .

EXPOSE 3000

CMD ["npm", "run", "dev"]
