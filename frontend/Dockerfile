# ── Frontend Dockerfile ───────────────────────────────────────────────────────
# Serves the static single-page app with nginx.
# The API_URL build-arg lets you bake the backend URL at build time.
# ─────────────────────────────────────────────────────────────────────────────

FROM nginx:alpine

# Copy the static site into nginx's default serve directory
COPY index.html /usr/share/nginx/html/index.html

# Lightweight nginx config — handles SPA routing and sets security headers
RUN printf 'server {\n\
    listen 8080;\n\
    root /usr/share/nginx/html;\n\
    index index.html;\n\
    gzip on;\n\
    gzip_types text/html text/css application/javascript;\n\
\n\
    add_header X-Frame-Options "SAMEORIGIN";\n\
    add_header X-Content-Type-Options "nosniff";\n\
\n\
    location / {\n\
        try_files $uri $uri/ /index.html;\n\
    }\n\
}\n' > /etc/nginx/conf.d/default.conf

EXPOSE 8080

CMD ["nginx", "-g", "daemon off;"]
