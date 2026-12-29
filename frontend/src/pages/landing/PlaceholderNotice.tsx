export interface PlaceholderNoticeProps {
  message: string;
}

export default function PlaceholderNotice({ message }: PlaceholderNoticeProps) {
  return (
    <p
      role="status"
      className="mt-4 rounded-lg border border-indigo-200 bg-indigo-50 px-4 py-3 text-sm font-medium text-indigo-800"
    >
      {message}
    </p>
  );
}
