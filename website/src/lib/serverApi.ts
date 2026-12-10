/**
 * Base URL of the FastAPI backend, as seen from the Next.js server.
 * Use it only in server code (server components, route handlers, sitemap);
 * browser code goes through the same-origin /api proxy instead.
 * Set API_URL_INTERNAL to override, e.g. http://api:8000 inside Docker Compose.
 */
export const INTERNAL_API_URL = process.env.API_URL_INTERNAL || 'http://localhost:8000';
