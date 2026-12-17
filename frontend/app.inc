# Shared by the HTTP and HTTPS servers.
# Upload limit: MAX_UPLOAD_MB (25) x MAX_FILES_PER_UPLOAD (20) plus multipart overhead.
client_max_body_size 520m;

gzip on;
gzip_types text/css application/javascript application/json image/svg+xml;
gzip_min_length 1024;

# 'unsafe-inline' styles are required by MUI/emotion and the charts; scripts are same-origin only.
add_header Content-Security-Policy "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'" always;
add_header X-Content-Type-Options nosniff always;
add_header X-Frame-Options DENY always;
add_header Referrer-Policy no-referrer always;
add_header Permissions-Policy "camera=(), microphone=(), geolocation=()" always;

location = /healthz {
  access_log off;
  default_type text/plain;
  return 200 "ok";
}

location /api/ {
  proxy_pass http://backend:8000;
  proxy_set_header Host $host;
  # overwrite (never append) so a client cannot spoof its address for throttling and the audit log
  proxy_set_header X-Forwarded-For $remote_addr;
  proxy_set_header X-Forwarded-Proto $scheme;
  proxy_set_header X-Request-ID $request_id;
  proxy_read_timeout 900s;
  proxy_send_timeout 900s;
  proxy_request_buffering off;
}

# hashed build assets never change: cache for a year
location /assets/ {
  expires 1y;
  add_header Cache-Control "public, immutable" always;
  add_header X-Content-Type-Options nosniff always;
  try_files $uri =404;
}

location / {
  add_header Cache-Control "no-cache" always;
  add_header Content-Security-Policy "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'" always;
  add_header X-Content-Type-Options nosniff always;
  add_header X-Frame-Options DENY always;
  add_header Referrer-Policy no-referrer always;
  try_files $uri /index.html;
}
