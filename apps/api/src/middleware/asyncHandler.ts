/**
 * Envolve handlers async para que rejeições sejam encaminhadas ao
 * errorHandler centralizado (Express 4 não captura promises sozinho).
 */

import type { RequestHandler } from "express";

export function asyncHandler(fn: RequestHandler): RequestHandler {
  return (req, res, next) => {
    Promise.resolve(fn(req, res, next)).catch(next);
  };
}
