# Static landing page served via nginx. Trivially small, scales to zero on
# Cloud Run. Build context is the repo root so the build can copy the
# landing/ directory wholesale.
#
# Build: docker buildx build -f landing/Dockerfile -t <tag> .
# (or `make landing-push` from the repo root.)

FROM nginx:1.27-alpine

# Strip the default site so our config wins.
RUN rm /etc/nginx/conf.d/default.conf

COPY landing/nginx.conf /etc/nginx/conf.d/default.conf
COPY landing/index.html /usr/share/nginx/html/index.html
COPY landing/en /usr/share/nginx/html/en
COPY landing/images /usr/share/nginx/html/images

# Cloud Run sends $PORT (typically 8080); nginx must bind there. The
# nginx.conf below uses `listen 8080`.
EXPOSE 8080

# Healthcheck so the Cloud Run startup probe has something to chew on.
HEALTHCHECK --interval=30s --timeout=5s --start-period=3s --retries=3 \
    CMD wget -qO- http://127.0.0.1:8080/ >/dev/null || exit 1

CMD ["nginx", "-g", "daemon off;"]
