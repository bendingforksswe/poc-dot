import { Component, inject } from '@angular/core';
import { FormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatSelectModule } from '@angular/material/select';
import { User } from '../../../model/user';
import { DataService } from '../../../services/data-service';

@Component({
  imports: [
    MatButtonModule,
    MatDialogModule,
    MatFormFieldModule,
    MatInputModule,
    MatSelectModule,
    ReactiveFormsModule,
  ],
  selector: "fd-add-home-dialog",
  templateUrl: './add-home-dialog.html',
  styleUrl: './add-home-dialog.scss',
})
export class AddHomeDialog {
  private readonly dataService = inject(DataService);
  private readonly dialogRef = inject(MatDialogRef<AddHomeDialog>);
  private readonly formBuilder = inject(FormBuilder);

  users: User[] = [];
  saving = false;

  readonly form = this.formBuilder.nonNullable.group({
    name: ['', Validators.required],
    ownerId: ['', Validators.required],
  });

  constructor() {
    this.dataService.getUsers().subscribe({
      next: (users) => this.users = users,
    });
  }

  cancel(): void {
    this.dialogRef.close();
  }

  submit(): void {
    if (this.form.invalid || this.saving) {
      return;
    }

    this.saving = true;
    const { name, ownerId } = this.form.getRawValue();
    this.dataService.addHome({ name, owner_id: ownerId }).subscribe({
      next: (home) => this.dialogRef.close(home),
      error: () => this.saving = false,
    });
  }
}
