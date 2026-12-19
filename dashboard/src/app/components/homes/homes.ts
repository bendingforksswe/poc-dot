import { AsyncPipe } from '@angular/common';
import { Component, inject } from '@angular/core';
import { MatCardModule } from '@angular/material/card';
import { MatGridListModule } from '@angular/material/grid-list';
import { Observable } from 'rxjs';
import { Home } from '../../model/home';
import { DataService } from '../../services/data-service';

@Component({
  imports: [AsyncPipe, MatCardModule, MatGridListModule],
  selector: 'fd-homes',
  styleUrl: './homes.scss',
  templateUrl: './homes.html',
})
export class Homes {
  private readonly dataService = inject(DataService);

  readonly homes$: Observable<Home[]> = this.dataService.getHomes();
}
