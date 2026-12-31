export type FetchSameOriginBlobOptions = RequestInit & {
  errorMessage?: string;
};

export async function fetchSameOriginBlob(
  url: string | URL,
  { errorMessage, ...init }: FetchSameOriginBlobOptions = {},
): Promise<Blob> {
  const response = await fetch(url, init);
  if (errorMessage !== undefined && !response.ok) {
    throw new Error(errorMessage);
  }
  return response.blob();
}

export async function fetchPngFile(
  url: string | URL,
  filename: string,
  options: FetchSameOriginBlobOptions & { useResponseType?: boolean } = {},
): Promise<File> {
  const { useResponseType, ...fetchOptions } = options;
  const blob = await fetchSameOriginBlob(url, fetchOptions);
  return new File([blob], filename, {
    type: useResponseType ? blob.type || "image/png" : "image/png",
  });
}
