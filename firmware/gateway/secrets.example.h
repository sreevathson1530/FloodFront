// Copy this file to secrets.h (git-ignored) and fill it in. Only needed for FF_OUTPUT_WIFI.
// Never commit secrets.h: the repository is public.
#pragma once

#define FF_WIFI_SSID "your-network"
#define FF_WIFI_PASSWORD "your-password"

// The key shown once when the gateway is registered in Settings -> Gateways.
#define FF_GATEWAY_KEY "ffgw_paste_the_key_here"

// Base URL of the FloodFront backend, without a trailing slash.
// http:// is only for a trusted local network. For https://, also set FF_ROOT_CA below.
#define FF_BACKEND_URL "http://192.168.1.10:8000"

// For an https:// backend: the PEM root certificate of its certificate chain.
// #define FF_ROOT_CA \
//   "-----BEGIN CERTIFICATE-----\n" \
//   "...\n" \
//   "-----END CERTIFICATE-----\n"
