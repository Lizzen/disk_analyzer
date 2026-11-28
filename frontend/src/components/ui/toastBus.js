let toastId = 0;
const toastListeners = new Set();

export function nextToastId() {
  toastId += 1;
  return toastId;
}

export function emitToast(toast) {
  toastListeners.forEach(listener => listener(toast));
}

export function subscribeToToasts(listener) {
  toastListeners.add(listener);
  return () => toastListeners.delete(listener);
}

