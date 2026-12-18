FROM python:3.14-slim AS builder

WORKDIR /src
COPY . .
RUN python3 tools/build_site.py

FROM nginxinc/nginx-unprivileged:1.29-alpine
COPY --from=builder /src/dist/site /usr/share/nginx/html
COPY nginx/default.conf /etc/nginx/conf.d/default.conf
EXPOSE 8080
