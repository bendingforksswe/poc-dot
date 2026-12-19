import { Component, inject, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatDialog, MatDialogModule } from '@angular/material/dialog';
import { MatGridListModule } from '@angular/material/grid-list';
import { Home } from '../../model/home';
import { DataService } from '../../services/data-service';
import { AddHomeDialog } from './add-home-dialog/add-home-dialog';

@Component({
  imports: [MatButtonModule, MatCardModule, MatDialogModule, MatGridListModule],
  selector: 'fd-homes',
  styleUrl: './homes.scss',
  templateUrl: './homes.html',
})
export class Homes {
  private readonly dataService = inject(DataService);
  private readonly dialog = inject(MatDialog);

  readonly homes = signal<Home[]>([]);

  constructor() {
    this.refreshHomes();
  }

  private refreshHomes(): void {
    this.dataService.getHomes().subscribe({
      next: (homes) => this.homes.set(homes),
    });
  }

  addHome(): void {
    const dialogRef = this.dialog.open(AddHomeDialog, {
      width: '420px',
      ariaLabel: 'Add home',
    });

    dialogRef.afterClosed().subscribe((created: Home | undefined) => {
      if (created) {
        this.refreshHomes();
      }
    });
  }
}
