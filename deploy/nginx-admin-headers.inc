# Response headers for the admin portal's static files (installed as
# /etc/nginx/auttar-admin-headers.inc). A location that sets add_header drops
# the server-level headers, so the shared ones are repeated here.
add_header X-Content-Type-Options nosniff always;
add_header Referrer-Policy no-referrer always;
add_header Strict-Transport-Security "max-age=86400" always;
add_header X-Frame-Options DENY always;
add_header X-Robots-Tag "noindex, nofollow" always;
add_header Permissions-Policy "camera=(), microphone=(), geolocation=()" always;
# The built portal has no inline script or style attribute and talks only to /v1/admin on this origin.
add_header Content-Security-Policy "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'" always;
