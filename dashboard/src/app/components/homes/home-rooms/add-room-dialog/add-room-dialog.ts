import { Component, inject } from '@angular/core';
import { FormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MAT_DIALOG_DATA, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { DataService } from '../../../../services/data-service';

export interface AddRoomDialogData {
  homeId: string;
}

@Component({
  imports: [
    MatButtonModule,
    MatDialogModule,
    MatFormFieldModule,
    MatInputModule,
    ReactiveFormsModule,
  ],
  templateUrl: './add-room-dialog.html',
  styleUrl: './add-room-dialog.scss',
})
export class AddRoomDialog {
  private readonly dataService = inject(DataService);
  private readonly dialogRef = inject(MatDialogRef<AddRoomDialog>);
  private readonly formBuilder = inject(FormBuilder);
  readonly data = inject<AddRoomDialogData>(MAT_DIALOG_DATA);

  saving = false;

  readonly form = this.formBuilder.nonNullable.group({
    name: ['', Validators.required],
  });

  cancel(): void {
    this.dialogRef.close();
  }

  submit(): void {
    if (this.form.invalid || this.saving) {
      return;
    }

    this.saving = true;
    const { name } = this.form.getRawValue();
    this.dataService.addRoom({ name, home_id: this.data.homeId }).subscribe({
      next: (room) => this.dialogRef.close(room),
      error: () => this.saving = false,
    });
  }
}
