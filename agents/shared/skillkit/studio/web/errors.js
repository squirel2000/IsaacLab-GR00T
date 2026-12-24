export function errorMessage(data, status, fallback) {
  const field = [data.file, data.path].filter(Boolean).join(' > ');
  return (field ? field + ': ' : '') + (data.error || fallback) + ' (' + (data.status || status) + ')';
}
