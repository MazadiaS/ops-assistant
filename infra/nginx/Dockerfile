FROM nginx:1.30-alpine
RUN install -d -o nginx -g nginx /var/lib/nginx-acme
COPY nginx.conf ops-locations.conf /etc/nginx/
COPY http.conf.template /etc/nginx/http/ops.conf.template
COPY proxy.conf.template /etc/nginx/proxy/ops.conf.template
COPY https.conf.template /etc/nginx/https/ops.conf.template
# Which of the three is used. docker-compose.prod.yml and docker-compose.https.yml choose the other two.
ENV NGINX_ENVSUBST_TEMPLATE_DIR=/etc/nginx/http NGINX_ENVSUBST_OUTPUT_DIR=/tmp
USER nginx
