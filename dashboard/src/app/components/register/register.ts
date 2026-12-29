import { HttpErrorResponse } from '@angular/common/http';
import { Component, inject, signal } from '@angular/core';
import {
  AbstractControl,
  FormControl,
  FormGroup,
  ReactiveFormsModule,
  ValidationErrors,
  ValidatorFn,
  Validators,
} from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { ErrorStateMatcher } from '@angular/material/core';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { RouterLink } from '@angular/router';
import { AuthService } from '../../services/auth-service';

export function registrationErrorMessage(error: unknown): string {
  if (error instanceof HttpErrorResponse && error.status === 409) {
    return 'An account with this email already exists';
  }
  return 'Unable to create your account right now.';
}

export interface PasswordRequirementCheck {
  key: string;
  label: string;
  met: boolean;
}

export function passwordRequirementChecks(password: string): PasswordRequirementCheck[] {
  return [
    { key: 'length', label: 'At least 8 characters', met: password.length >= 8 },
    { key: 'uppercase', label: 'An uppercase letter', met: /[A-Z]/.test(password) },
    { key: 'lowercase', label: 'A lowercase letter', met: /[a-z]/.test(password) },
    { key: 'number', label: 'A number', met: /\d/.test(password) },
    { key: 'special', label: 'A special character', met: /[^A-Za-z0-9]/.test(password) },
  ];
}

const passwordPolicyValidator: ValidatorFn = (
  control: AbstractControl,
): ValidationErrors | null => {
  const password = control.value;
  if (typeof password !== 'string' || password.length === 0) {
    return null;
  }
  return passwordRequirementChecks(password).every((requirement) => requirement.met)
    ? null
    : { zitadelPasswordPolicy: true };
};

export const passwordMatchValidator: ValidatorFn = (
  control: AbstractControl,
): ValidationErrors | null => {
  const password = control.get('password')?.value;
  const confirmPassword = control.get('confirmPassword')?.value;
  if (!confirmPassword || password === confirmPassword) {
    return null;
  }
  return { passwordMismatch: true };
};

@Component({
  imports: [
    ReactiveFormsModule,
    MatButtonModule,
    MatFormFieldModule,
    MatInputModule,
    MatProgressSpinnerModule,
    RouterLink,
  ],
  selector: 'fd-register',
  styleUrl: './register.scss',
  templateUrl: './register.html',
})
export class Register {
  private readonly auth = inject(AuthService);

  readonly form = new FormGroup(
    {
      firstName: new FormControl('', {
        nonNullable: true,
        validators: [Validators.required, Validators.maxLength(100)],
      }),
      lastName: new FormControl('', {
        nonNullable: true,
        validators: [Validators.required, Validators.maxLength(100)],
      }),
      email: new FormControl('', {
        nonNullable: true,
        validators: [Validators.required, Validators.email, Validators.maxLength(254)],
      }),
      password: new FormControl('', {
        nonNullable: true,
        validators: [
          Validators.required,
          Validators.minLength(8),
          Validators.maxLength(256),
          passwordPolicyValidator,
        ],
      }),
      confirmPassword: new FormControl('', {
        nonNullable: true,
        validators: [Validators.required],
      }),
    },
    { validators: passwordMatchValidator },
  );

  readonly confirmPasswordErrorMatcher: ErrorStateMatcher = {
    isErrorState: (control, form) =>
      !!control &&
      (control.invalid || this.form.hasError('passwordMismatch')) &&
      (control.touched || control.dirty || !!form?.submitted),
  };

  get passwordChecks(): PasswordRequirementCheck[] {
    return passwordRequirementChecks(this.form.controls.password.value);
  }

  readonly submitting = signal(false);
  readonly registered = signal(false);
  readonly error = signal('');

  submit(): void {
    if (this.form.invalid || this.submitting()) {
      this.form.markAllAsTouched();
      return;
    }

    this.submitting.set(true);
    this.error.set('');
    const { firstName, lastName, email, password } = this.form.getRawValue();
    this.auth.register({ firstName, lastName, email, password }).subscribe({
      next: () => {
        this.registered.set(true);
        this.submitting.set(false);
      },
      error: (error: unknown) => {
        this.error.set(registrationErrorMessage(error));
        this.submitting.set(false);
      },
    });
  }
}
