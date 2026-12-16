import { FieldValues, Path, UseFormSetError } from 'react-hook-form';
import { ApiProblem } from '../api/http';

/**
 * Copy the server's field errors onto the form. Returns the message to show
 * above the form, or null when every error was attached to a field.
 */
export function applyProblem<T extends FieldValues>(
  problem: ApiProblem,
  setError: UseFormSetError<T>,
  fields: readonly Path<T>[],
): string | null {
  let unplaced = false;
  for (const [name, messages] of Object.entries(problem.fields)) {
    if ((fields as readonly string[]).includes(name)) {
      setError(name as Path<T>, { type: 'server', message: messages.join(' ') });
    } else {
      unplaced = true;
    }
  }
  return Object.keys(problem.fields).length === 0 || unplaced ? problem.message : null;
}
