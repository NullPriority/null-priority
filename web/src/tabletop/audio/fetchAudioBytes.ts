export async function fetchAudioBytes(
  url: string | URL,
  errorMessage: string,
  init?: RequestInit,
): Promise<ArrayBuffer> {
  const response = await fetch(url, init);
  if (!response.ok) throw new Error(errorMessage);
  return response.arrayBuffer();
}
