import { ValidationResult as ValidationResultType } from '../types'

interface ValidationResultProps {
  result: ValidationResultType
}

export default function ValidationResult({ result }: ValidationResultProps) {
  return (
    <div className="card-dark">
      <div className="accent-line mb-4"></div>
      <h3 className="text-2xl font-bold mb-6 text-dark-ink">
        Validation Results ({result.passed_count}/{result.total_count})
      </h3>

      {result.checks.map((check, idx) => (
        <div
          key={idx}
          className={`p-4 mb-4 rounded-lg border-2 ${
            check.passed
              ? 'bg-light-teal/10 border-light-teal'
              : 'bg-light-poppy/10 border-light-poppy'
          }`}
        >
          <div className="flex items-start gap-3">
            <span className="text-2xl flex-shrink-0">
              {check.passed ? '✅' : '❌'}
            </span>
            <div className="flex-grow">
              <h4 className="font-bold text-lg mb-1 text-dark-ink">{check.name}</h4>
              <p className="text-ink mb-2 leading-relaxed">{check.description}</p>

              {!check.passed && check.hint && (
                <div className="mt-3 p-3 bg-yellow/10 border-l-4 border-yellow rounded">
                  <p className="text-dark-ink">
                    <span className="font-bold">💡 Hint:</span> {check.hint}
                  </p>
                </div>
              )}

              {(check.actual_value || check.expected_value) && (
                <div className="mt-3 text-sm space-y-2">
                  {check.actual_value && (
                    <p className="text-ink">
                      <span className="font-medium">Actual:</span>{' '}
                      <code className="bg-light-grey px-2 py-1 rounded border border-developer-blue text-dark-ink font-mono">
                        {check.actual_value}
                      </code>
                    </p>
                  )}
                  {check.expected_value && (
                    <p className="text-ink">
                      <span className="font-medium">Expected:</span>{' '}
                      <code className="bg-light-grey px-2 py-1 rounded border border-developer-blue text-dark-ink font-mono">
                        {check.expected_value}
                      </code>
                    </p>
                  )}
                </div>
              )}
            </div>
          </div>
        </div>
      ))}

      {result.all_passed ? (
        <div className="mt-6 p-6 bg-light-teal/10 border-2 border-light-teal rounded-lg">
          <p className="text-dark-ink font-bold text-xl mb-2">
            🎉 Congratulations!
          </p>
          <p className="text-ink mb-4">You've completed this exercise!</p>
          <a href="/exercises" className="btn-primary inline-block">
            Next Exercise →
          </a>
        </div>
      ) : (
        <div className="mt-6 p-4 bg-yellow/10 border-l-4 border-yellow rounded-lg">
          <p className="text-dark-ink font-bold mb-1">Keep working!</p>
          <p className="text-ink">
            {result.total_count - result.passed_count} checks remaining.
          </p>
        </div>
      )}
    </div>
  )
}
