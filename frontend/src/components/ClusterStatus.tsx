interface ClusterStatusProps {
  clusterUrl: string
  username: string
  password: string
  kibanaUrl: string
}

export default function ClusterStatus({
  clusterUrl,
  username,
  password,
  kibanaUrl,
}: ClusterStatusProps) {
  const copyToClipboard = (text: string) => {
    navigator.clipboard.writeText(text)
    // TODO: Show toast notification
    alert('Copied to clipboard!')
  }

  return (
    <div className="bg-light-grey rounded-lg p-6 border-2 border-developer-blue">
      <h3 className="text-xl font-bold mb-4 text-dark-ink">Cluster Connection Info</h3>

      <div className="space-y-4">
        <div>
          <p className="text-ink text-sm font-medium mb-2">Elasticsearch URL</p>
          <div className="flex items-center gap-2">
            <code className="flex-grow bg-white px-4 py-2 rounded border border-developer-blue text-sm text-dark-ink font-mono">
              {clusterUrl}
            </code>
            <button
              onClick={() => copyToClipboard(clusterUrl)}
              className="text-light-teal hover:text-elastic-blue transition-colors text-xl"
              title="Copy to clipboard"
            >
              📋
            </button>
          </div>
        </div>

        <div>
          <p className="text-ink text-sm font-medium mb-2">Username</p>
          <code className="block bg-white px-4 py-2 rounded border border-developer-blue text-sm text-dark-ink font-mono">
            {username}
          </code>
        </div>

        <div>
          <p className="text-ink text-sm font-medium mb-2">Password</p>
          <div className="flex items-center gap-2">
            <code className="flex-grow bg-white px-4 py-2 rounded border border-developer-blue text-sm text-dark-ink font-mono">
              {password}
            </code>
            <button
              onClick={() => copyToClipboard(password)}
              className="text-light-teal hover:text-elastic-blue transition-colors text-xl"
              title="Copy to clipboard"
            >
              📋
            </button>
          </div>
        </div>

        <div className="pt-4 border-t-2 border-developer-blue/20">
          <a
            href={kibanaUrl}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-2 text-elastic-blue hover:text-light-teal font-medium transition-colors"
          >
            Open Kibana Dev Tools →
          </a>
        </div>
      </div>
    </div>
  )
}
