import { HttpErrorResponse } from '@angular/common/http';
import { describe, expect, it } from 'vitest';
import { FormControl, FormGroup } from '@angular/forms';
import {
  passwordMatchValidator,
  passwordRequirementChecks,
  registrationErrorMessage,
} from './register';

describe('passwordRequirementChecks', () => {
  it('marks every default Zitadel password requirement as met', () => {
    const checks = passwordRequirementChecks('Passphrase1!');

    expect(checks.every((check) => check.met)).toBe(true);
  });

  it('reports unmet requirements while the password is being entered', () => {
    const checks = passwordRequirementChecks('short');

    expect(checks.filter((check) => !check.met).map((check) => check.key)).toEqual([
      'length',
      'uppercase',
      'number',
      'special',
    ]);
  });
});

describe('passwordMatchValidator', () => {
  it('rejects a confirmation that differs from the password', () => {
    const form = new FormGroup(
      {
        password: new FormControl('Passphrase1!'),
        confirmPassword: new FormControl('Different1!'),
      },
      { validators: passwordMatchValidator },
    );

    expect(form.hasError('passwordMismatch')).toBe(true);
  });

  it('accepts a matching password confirmation', () => {
    const form = new FormGroup(
      {
        password: new FormControl('Passphrase1!'),
        confirmPassword: new FormControl('Passphrase1!'),
      },
      { validators: passwordMatchValidator },
    );

    expect(form.hasError('passwordMismatch')).toBe(false);
  });
});

describe('registrationErrorMessage', () => {
  it('shows a specific message for an existing account', () => {
    expect(registrationErrorMessage(new HttpErrorResponse({ status: 409 }))).toBe(
      'An account with this email already exists',
    );
  });

  it('uses a generic message for all other errors', () => {
    expect(
      registrationErrorMessage(
        new HttpErrorResponse({ status: 500, error: { error: 'Internal details' } }),
      ),
    ).toBe('Unable to create your account right now.');
    expect(registrationErrorMessage(new Error('Network failed'))).toBe(
      'Unable to create your account right now.',
    );
  });
});
