import type {World} from "../worlds";

// One physical material specification feeds both the worker's pigment and
// the tessellator. The colour map never contains a picture of a scene.
type Grain="oak"|"lacquer"|"ice"|"alloy"|"stone"|"obsidian"|"sand"|"water"|"marble"|"leather"|"shale";
type Course="boards"|"pavers"|"sectors"|"hex"|"continuous"|"coffers";
type Bed={grain:Grain;course:Course;scale:number;low:string;high:string;metal:string;
  rough:number;reflect:number};

function bed(grain:Grain,course:Course,scale:number,low:string,high:string,metal:string,rough:number,reflect:number):Bed{
  return {grain,course,scale,low,high,metal,rough,reflect};
}

export const beds:Record<World,Bed>={
  forge:bed("stone","pavers",121,"#231d22","#745243","#bf6137",.72,.16),
  tide:bed("water","continuous",1,"#062030","#26627d","#6694a4",.37,.17),
  grove:bed("shale","continuous",1,"#0b2125","#546e44","#9a8447",.86,.05),
  orrery:bed("obsidian","sectors",149,"#0c1729","#3c5d86","#b98b5f",.5,.32),
  glacier:bed("ice","continuous",1,"#0d2440","#4388ae","#6cabbf",.36,.21),
  rose:bed("marble","sectors",162,"#181629","#664561","#deae79",.43,.2),
  dune:bed("sand","continuous",1,"#261e20","#90623f","#c28148",.84,.06),
  storm:bed("alloy","pavers",175,"#0f1d30","#3a5677","#77949f",.48,.35),
  reef:bed("water","continuous",.65,"#0a2735","#287b81","#ca8755",.4,.14),
  sakura:bed("lacquer","boards",92,"#25171e","#7f414a","#b67161",.57,.18),
  clock:bed("alloy","sectors",109,"#251d22","#634235","#c18949",.49,.42),
  library:bed("leather","coffers",374,"#26161b","#76453a","#d39757",.8,.04),
  fen:bed("shale","continuous",1,"#181b30","#524269","#649e9c",.72,.09),
  maple:bed("oak","boards",126,"#2b1c1c","#83502e","#ae7444",.68,.07),
  voyage:bed("shale","pavers",151,"#152534","#536e87","#cb9c57",.56,.11),
  jade:bed("marble","sectors",202,"#0b2925","#5a9177","#89ad7e",.4,.13),
  crypt:bed("stone","coffers",135,"#111e2a","#365458","#638a83",.68,.16),
  paper:bed("lacquer","boards",158,"#0e2031","#405f6f","#b78152",.52,.22),
  hive:bed("stone","hex",64,"#2d1820","#855025","#c47631",.68,.22),
  eclipse:bed("obsidian","sectors",217,"#190f21","#532c48","#bd704d",.45,.28),
  lido:bed("water","hex",106,"#082b3f","#2e878e","#b0a269",.35,.18),
  transit:bed("obsidian","continuous",1,"#0b1024","#3c416a","#856eb4",.52,.23),
};
