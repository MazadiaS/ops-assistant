FROM nginx:1.30-alpine
RUN install -d -o nginx -g nginx /var/lib/nginx-acme
COPY nginx.conf ops-locations.conf /etc/nginx/
COPY http.conf.template /etc/nginx/http/ops.conf.template
COPY https.conf.template /etc/nginx/https/ops.conf.template
# Which of the two is used. docker-compose.https.yml chooses the other one.
ENV NGINX_ENVSUBST_TEMPLATE_DIR=/etc/nginx/http NGINX_ENVSUBST_OUTPUT_DIR=/tmp
USER nginx
