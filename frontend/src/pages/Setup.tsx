import { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import api from '../api/client';

export function Setup() {
  const navigate = useNavigate();
  const [apiKey, setApiKey] = useState('');
  const [isVerifying, setIsVerifying] = useState(false);
  const [isSaving, setIsSaving] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');

  useEffect(() => {
    // Check if already configured
    const checkConfig = async () => {
      try {
        const status = await api.getConfigStatus();
        if (status.configured) {
          navigate('/exercises');
        }
      } catch (err) {
        console.error('Failed to check config status:', err);
      }
    };
    checkConfig();
  }, [navigate]);

  const handleVerifyAndSave = async () => {
    if (!apiKey.trim()) {
      setError('Please enter an API key');
      return;
    }

    setError('');
    setSuccess('');
    setIsVerifying(true);

    try {
      // First verify the API key
      const verifyResult = await api.verifyApiKey(apiKey);

      if (!verifyResult.valid) {
        setError(verifyResult.message || 'Invalid API key');
        setIsVerifying(false);
        return;
      }

      // API key is valid, now save it
      setIsSaving(true);
      await api.saveConfig({ ec_api_key: apiKey });

      setSuccess('Configuration saved successfully!');
      setIsSaving(false);
      setIsVerifying(false);

      // Redirect to exercises after 1 second
      setTimeout(() => {
        navigate('/exercises');
      }, 1000);
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Failed to save configuration');
      setIsVerifying(false);
      setIsSaving(false);
    }
  };

  return (
    <div className="min-h-screen bg-developer-blue flex items-center justify-center p-8">
      <div className="max-w-2xl w-full">
        {/* Elastic Brand: White card with Developer Blue border */}
        <div className="card-dark shadow-2xl">
          <div className="mb-8">
            <div className="accent-line mb-4"></div>
            <h1 className="text-4xl font-bold text-elastic-blue mb-3">
              Welcome to Chaos Training Platform
            </h1>
            <p className="text-ink text-lg">
              Let's get started by configuring your Elastic Cloud API key.
            </p>
          </div>

          {/* Elastic Brand: Light Grey info box */}
          <div className="bg-light-grey rounded-lg p-6 mb-6 border-l-4 border-elastic-blue">
            <h2 className="text-xl font-bold text-dark-ink mb-4">
              What you'll need:
            </h2>
            <ul className="space-y-3 text-ink">
              <li className="flex items-start">
                <span className="text-light-teal font-bold mr-3 text-xl">1.</span>
                <div>
                  <strong className="text-dark-ink">Elastic Cloud Account</strong>
                  <p className="text-sm text-ink">
                    Sign up at{' '}
                    <a
                      href="https://cloud.elastic.co"
                      target="_blank"
                      rel="noopener noreferrer"
                      className="text-elastic-blue hover:underline font-medium"
                    >
                      cloud.elastic.co
                    </a>
                  </p>
                </div>
              </li>
              <li className="flex items-start">
                <span className="text-light-teal font-bold mr-3 text-xl">2.</span>
                <div>
                  <strong className="text-dark-ink">API Key</strong>
                  <p className="text-sm text-ink">
                    Create an API key at{' '}
                    <a
                      href="https://cloud.elastic.co/deployment-features/keys"
                      target="_blank"
                      rel="noopener noreferrer"
                      className="text-elastic-blue hover:underline font-medium"
                    >
                      cloud.elastic.co/deployment-features/keys
                    </a>
                  </p>
                </div>
              </li>
              <li className="flex items-start">
                <span className="text-light-teal font-bold mr-3 text-xl">3.</span>
                <div>
                  <strong className="text-dark-ink">Budget</strong>
                  <p className="text-sm text-ink">
                    Each exercise costs approximately $2-5 to run
                  </p>
                </div>
              </li>
            </ul>
          </div>

          <div className="space-y-4">
            <div>
              <label htmlFor="apiKey" className="block text-dark-ink font-semibold mb-2">
                Elastic Cloud API Key
              </label>
              <input
                id="apiKey"
                type="password"
                value={apiKey}
                onChange={(e) => setApiKey(e.target.value)}
                placeholder="Enter your API key"
                className="w-full px-4 py-3 bg-white border-2 border-developer-blue rounded-lg text-dark-ink placeholder-ink/50 focus:outline-none focus:border-elastic-blue focus:ring-2 focus:ring-elastic-blue/20"
                disabled={isVerifying || isSaving}
              />
              <p className="text-sm text-ink mt-2">
                Your API key will be stored securely in a local database and never sent to any third parties.
              </p>
            </div>

            {/* Elastic Brand: Light Poppy for errors */}
            {error && (
              <div className="bg-light-poppy/10 border-l-4 border-light-poppy rounded-lg p-4">
                <p className="text-light-poppy font-medium">{error}</p>
              </div>
            )}

            {/* Elastic Brand: Light Teal for success */}
            {success && (
              <div className="bg-light-teal/10 border-l-4 border-light-teal rounded-lg p-4">
                <p className="text-light-teal font-medium">{success}</p>
              </div>
            )}

            <button
              onClick={handleVerifyAndSave}
              disabled={isVerifying || isSaving || !apiKey.trim()}
              className="w-full btn-primary disabled:bg-gray-400 disabled:cursor-not-allowed"
            >
              {isVerifying
                ? 'Verifying API Key...'
                : isSaving
                ? 'Saving Configuration...'
                : 'Save Configuration'}
            </button>
          </div>

          {/* Elastic Brand: Light Grey box with Developer Blue border for info */}
          <div className="mt-6 pt-6 border-t-2 border-developer-blue/20">
            <h3 className="text-dark-ink font-bold mb-2 flex items-center gap-2">
              <span className="text-xl">🔒</span>
              Security Note
            </h3>
            <p className="text-sm text-ink leading-relaxed">
              This is a local training application. Your API key is stored in a local SQLite database
              at <code className="bg-light-grey px-2 py-1 rounded text-dark-ink font-mono text-xs border border-developer-blue/30">~/.chaos-platform/state.db</code> and
              is only used to create and manage your training clusters.
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}
